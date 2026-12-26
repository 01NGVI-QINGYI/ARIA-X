"""Model router: role→model mapping, retries, budget accounting, eventing."""

from __future__ import annotations

import time
from typing import Callable, Any, Sequence

from ..config import AriaXConfig, LLMConfig
from ..errors import BudgetExceeded, LLMError, ProtocolError
from ..events import LLM_CALL
from ..util import approx_tokens, truncate
from .base import ChatMessage, LLMProvider, LLMResponse
from .jsonmode import extract_json, validate_shape
from .mock import MockProvider
from .openai import OpenAIProvider


def build_provider(config: LLMConfig) -> LLMProvider:
    """Instantiate the configured provider (imports stay lazy)."""
    provider = (config.provider or "mock").lower()
    if provider in {"mock", "scenario"}:
        if provider == "scenario":
            from .scenario import ScenarioProvider  # local import to avoid cycles
            return ScenarioProvider.from_config(config)
        return MockProvider()
    if provider in {"openai", "ollama"}:
        return OpenAIProvider(
            base_url=config.resolved_base_url(),
            api_key=config.api_key,
            model=config.model,
            timeout=config.timeout,
            extra_headers=config.extra_headers,
            extra_body=config.extra_body,
            name=provider,
        )
    if provider == "anthropic":
        from .anthropic import AnthropicProvider
        return AnthropicProvider(
            base_url=config.resolved_base_url() or "https://api.anthropic.com",
            api_key=config.api_key,
            model=config.model,
            timeout=config.timeout,
            extra_headers=config.extra_headers,
            extra_body=config.extra_body,
        )
    raise LLMError(f"unsupported provider '{config.provider}'", provider=config.provider)


class ModelRouter:
    """Single entry point for all model calls in an engagement."""

    def __init__(self, config: AriaXConfig, *, budget: Any = None, events: Any = None,
                 project_id: str = "", run_id: str = "", provider: LLMProvider | None = None) -> None:
        self.config = config
        self.llm = config.llm
        self.budget = budget
        self.events = events
        self.project_id = project_id
        self.run_id = run_id
        self.provider = provider or build_provider(config.llm)
        self.calls = 0
        self._tried_profiles: set[int] = set()  # ids of providers already tried
        # v0.8.0 failover chain: build providers from named profiles.
        self._chain: list[tuple[str, LLMProvider]] = []
        self._chain_index = 0  # for rotate mode
        self._build_chain()
        # v0.8.0: if a chain is configured, start with the first profile.
        if self._chain:
            self.provider = self._chain[0][1]

    def _build_chain(self) -> None:
        """Build the ordered provider chain from llm.chain profile names."""
        chain_names = list(getattr(self.llm, "chain", []) or [])
        profiles = getattr(self.llm, "profiles", {}) or {}
        if not chain_names or not profiles:
            return  # no chain configured: single-provider classic mode
        for name in chain_names:
            profile = profiles.get(name)
            if profile is None:
                continue
            # Handle raw dicts from TOML (not yet converted to LLMProfile).
            if isinstance(profile, dict):
                from ..config import LLMProfile
                profile = LLMProfile(
                    provider=str(profile.get("provider", "openai")),
                    base_url=str(profile.get("base_url", "")),
                    api_key=str(profile.get("api_key", "")),
                    model=str(profile.get("model", "")))
            # Build a provider from this profile's settings.
            prof_config = LLMConfig(
                provider=profile.provider,
                base_url=profile.base_url,
                api_key=profile.api_key,
                model=profile.model,
                timeout=self.llm.timeout,
                max_retries=0,  # chain handles retries, not the provider
                tool_mode=self.llm.tool_mode,
                json_mode=self.llm.json_mode,
                extra_headers=self.llm.extra_headers,
                extra_body=self.llm.extra_body,
            )
            try:
                self._chain.append((name, build_provider(prof_config)))
            except Exception:
                continue  # skip profiles that fail to instantiate

    def _failover(self, exc: LLMError, tried: set[int] | None = None) -> bool:
        """Try the next UNTRIED provider in the chain. Returns True if found.

        Uses the *tried* set (per-call) to skip providers already attempted.
        Returns False when all providers have been tried (prevents re-calling
        the last node in a loop).
        """
        if not self._chain or len(self._chain) <= 1:
            return False
        tried = tried or set()
        # Find the next provider NOT in the tried set.
        for offset in range(1, len(self._chain)):
            idx = (self._chain_index + offset) % len(self._chain)
            if id(self._chain[idx][1]) not in tried:
                self._chain_index = idx
                name, provider = self._chain[idx]
                self.provider = provider
                self.llm.model = provider.model  # type: ignore[attr-defined]
                is_400 = getattr(exc, "status", 0) == 400
                if self.events is not None:
                    self.events.emit(
                        "llm.failover",
                        project_id=self.project_id, run_id=self.run_id,
                        data={"to_profile": name,
                              "reason": "400_refusal" if is_400 else "error",
                              "original_error": str(exc)[:200]})
                return True
        return False  # all providers tried: no fallback

    # ------------------------------------------------------------------

    def set_provider(self, provider: LLMProvider) -> None:
        self.provider = provider

    def chat(self, role: str, messages: Sequence[ChatMessage], tools: Sequence[dict[str, Any]] | None = None,
             *, temperature: float | None = None, max_tokens: int | None = None,
             json_mode: bool | None = None, task_id: str = "", tool_choice: str | None = None,
             on_delta: Callable[[str], None] | None = None) -> LLMResponse:
        if self.budget is not None:
            self.budget.check_llm()
        # Reset tried profiles for this call (fresh start per request).
        self._tried_profiles.clear()
        # v0.8.0: rotate the provider on every call if configured.
        if getattr(self.llm, "rotate", False) and len(self._chain) > 1:
            self._chain_index = (self._chain_index + 1) % len(self._chain)
            self.provider = self._chain[self._chain_index][1]
        model = self.llm.model_for(role)
        # A per-role model is only honored when the provider instance allows it.
        if getattr(self.provider, "model", None) != model and role != "default" and self.llm.role_models:
            self._set_model(model)

        max_retries = max(0, int(self.llm.max_retries))
        last_error: LLMError | None = None
        started = time.monotonic()
        # v0.8.0: outer loop over providers in the chain, inner retry per provider.
        # When a provider fails, _failover() switches self.provider and we
        # reset the retry counter to give the new provider a fresh start.
        attempt = 0
        providers_tried: set[int] = set()  # per-call, not shared across calls
        while True:
            try:
                stream_fn = getattr(self.provider, "chat_stream", None)
                can_stream = (on_delta is not None and callable(stream_fn)
                              and bool(getattr(self.provider, "supports_stream",
                                               lambda _t: False)(tools)))
                if can_stream:
                    response = stream_fn(
                        messages, tools, on_delta=on_delta,
                        temperature=self.llm.temperature if temperature is None else temperature,
                        max_tokens=max_tokens or self.llm.max_tokens,
                        json_mode=self.llm.json_mode if json_mode is None else json_mode,
                    )
                else:
                    response = self.provider.chat(
                        messages,
                        tools,
                        temperature=self.llm.temperature if temperature is None else temperature,
                        max_tokens=max_tokens or self.llm.max_tokens,
                        json_mode=self.llm.json_mode if json_mode is None else json_mode,
                        **({"tool_choice": tool_choice} if tool_choice else {}),
                    )
                duration = time.monotonic() - started
                self._record(role, response, duration, task_id, messages)
                return response
            except LLMError as exc:
                last_error = exc
                retryable = bool(exc.details.get("retryable")) or exc.status in {408, 409, 425, 429, 500, 502, 503, 504, 529}
                # 400 safety refusal: check for known refusal keywords.
                is_safety_refusal = False
                if getattr(exc, "status", 0) == 400:
                    error_text = str(exc).lower()
                    is_safety_refusal = any(marker in error_text for marker in (
                        "content_filter", "content_policy", "cyber_policy",
                        "safety", "refusal", "moderation", "inappropriate"))
                # Determine if we should failover to the next provider.
                should_failover = False
                if is_safety_refusal:
                    should_failover = True  # always try the next provider on safety refusal
                elif retryable and attempt >= max_retries:
                    should_failover = True  # local retries exhausted
                elif not retryable and not is_safety_refusal:
                    should_failover = False  # hard error: don't try other providers

                if should_failover and id(self.provider) not in providers_tried:
                    providers_tried.add(id(self.provider))
                    if self._failover(exc, providers_tried):
                        attempt = 0  # reset retries for the new provider
                        continue  # while True: try the new provider

                if not retryable:
                    raise  # hard error (incl. 400 safety refusal with no fallback)

                if attempt >= max_retries:
                    raise  # all retries exhausted, no more providers

                time.sleep(min(8.0, 0.6 * (2 ** attempt)))
                attempt += 1
            except Exception as exc:  # provider adapters should wrap, but stay safe
                raise LLMError(f"{type(exc).__name__}: {exc}", provider=getattr(self.provider, "name", "?"))
        raise last_error or LLMError("model call failed", provider=getattr(self.provider, "name", "?"))

    def json(self, role: str, messages: Sequence[ChatMessage], schema: dict[str, Any] | None = None,
             *, retries: int = 2, task_id: str = "", temperature: float | None = None,
             max_tokens: int | None = None,
             on_delta: Callable[[str], None] | None = None) -> tuple[Any, LLMResponse]:
        """Call the model and parse a JSON object, retrying once on invalid shape."""
        convo = list(messages)
        last_error = ""
        last_response: LLMResponse | None = None
        for attempt in range(max(1, retries + 1)):
            response = self.chat(role, convo, temperature=temperature, max_tokens=max_tokens,
                                 json_mode=True, task_id=task_id, on_delta=on_delta)
            last_response = response
            try:
                data = extract_json(response.content)
            except ValueError as exc:
                last_error = str(exc)
                if attempt >= retries:
                    break
                convo = list(messages) + [
                    ChatMessage.assistant(response.content[:2000]),
                    ChatMessage.user(
                        "The previous reply was not valid JSON. Return ONLY one JSON object, with no "
                        "markdown fences or prose. The exact error: " + last_error
                    ),
                ]
                continue
            errors = validate_shape(data, schema) if schema else []
            if not errors:
                return data, response
            last_error = "; ".join(errors[:8])
            if attempt >= retries:
                break
            convo = list(messages) + [
                ChatMessage.assistant(truncate(response.content, 2000)),
                ChatMessage.user(
                    "The JSON was rejected by the contract validator. Fix these errors and return ONLY "
                    "the corrected JSON object:\n- " + "\n- ".join(errors[:8])
                ),
            ]
        raise ProtocolError(f"model output failed JSON contract: {last_error}",
                            tool=role, content=truncate(last_response.content if last_response else "", 800))

    # ------------------------------------------------------------------

    def _record(self, role: str, response: LLMResponse, duration: float, task_id: str,
                messages: Sequence[ChatMessage] | None = None) -> None:
        self.calls += 1
        prompt = response.prompt_tokens or approx_tokens(
            "".join(m.content or "" for m in (messages or [])))
        completion = response.completion_tokens or approx_tokens(response.content)
        response.prompt_tokens = prompt
        response.completion_tokens = completion
        if self.budget is not None:
            self.budget.record_llm(prompt, completion)
        if self.events is not None:
            self.events.emit(
                LLM_CALL,
                project_id=self.project_id,
                run_id=self.run_id,
                task_id=task_id,
                data={
                    "role": role,
                    "model": response.model or self.llm.model,
                    "provider": getattr(self.provider, "name", "?"),
                    "duration_ms": round(duration * 1000),
                    "prompt_tokens": prompt,
                    "completion_tokens": completion,
                    "tool_calls": [tc.name for tc in response.tool_calls],
                    "content_preview": truncate(response.content, 400),
                },
            )

    def _set_model(self, model: str) -> None:
        try:
            self.provider.model = model  # type: ignore[attr-defined]
        except Exception:
            pass
