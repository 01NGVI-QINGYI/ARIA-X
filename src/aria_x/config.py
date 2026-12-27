"""Configuration loading for ARIA-X.

Precedence: dataclass defaults < TOML/JSON file < environment variables <
explicit overrides. The file is TOML on Python 3.11+; JSON is accepted as a
fallback for minimal environments.

A minimal engagement config looks like::

    [scope]
    authorized = true
    targets = ["127.0.0.1", "*.example.test"]

    [llm]
    provider = "openai"
    base_url = "https://api.deepseek.com/v1"
    model = "deepseek-chat"
"""

from __future__ import annotations

import copy
import json
import os
import secrets
from dataclasses import asdict, dataclass, field, fields, is_dataclass
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import urlsplit, urlunsplit

from .errors import ConfigError
from .util import as_list, json_loads, normalize_base_url, parse_bool

try:  # Python 3.11+
    import tomllib as _toml
except ModuleNotFoundError:  # pragma: no cover - only on older interpreters
    _toml = None

_REDACTED_SENTINEL = "***"

# Fields that hold derived/runtime state and must never be loaded from a file.
_INTERNAL_FIELDS = frozenset({"unknown_keys"})
_REDACTED_EXPORT_KEY = "_redacted_export"


# ---------------------------------------------------------------------------
# sections
# ---------------------------------------------------------------------------


#: v0.8.0 noise governor presets. Each preset overrides scope.max_rps
#: and adds burst/in-flight/jitter/backoff parameters to the RateLimiter.
NOISE_PROFILES: dict[str, dict[str, float]] = {
    # Quiet: slow, low-concurrency, polite jitter — for sensitive targets.
    "quiet":      {"max_rps": 1.0, "max_burst": 1, "max_in_flight": 2,
                   "jitter_ms": 500.0, "backoff_429_ms": 10_000.0},
    # Balanced: the default feel of a careful human tester.
    "balanced":   {"max_rps": 3.0, "max_burst": 3, "max_in_flight": 4,
                   "jitter_ms": 200.0, "backoff_429_ms": 5_000.0},
    # Aggressive: fast enumeration, for isolated labs that can take it.
    "aggressive": {"max_rps": 10.0, "max_burst": 10, "max_in_flight": 8,
                    "jitter_ms": 0.0, "backoff_429_ms": 1_000.0},
}


@dataclass(slots=True)
class LLMProfile:
    """A named LLM provider configuration for the failover chain (v0.8.0).

    Each profile is a complete provider setup: its own base_url, api_key
    and model. Profiles are referenced by name in ``llm.chain``.
    """
    provider: str = "openai"            # openai | anthropic | ollama
    base_url: str = ""
    api_key: str = ""
    model: str = ""

    def resolved_base_url(self) -> str:
        url = normalize_base_url(self.base_url)
        if not url:
            if self.provider == "openai":
                url = "https://api.openai.com/v1"
            elif self.provider == "anthropic":
                url = "https://api.anthropic.com"
            elif self.provider == "ollama":
                url = "http://127.0.0.1:11434/v1"
        return url


@dataclass(slots=True)
class LLMConfig:
    provider: str = "mock"              # mock | scenario | openai | anthropic | ollama
    base_url: str = ""
    api_key: str = ""
    model: str = "deepseek-chat"
    temperature: float = 0.2
    max_tokens: int = 4096
    timeout: float = 120.0
    max_retries: int = 2
    tool_mode: str = "auto"             # auto | native | prompt
    json_mode: bool = True
    role_models: dict[str, str] = field(default_factory=dict)
    extra_headers: dict[str, str] = field(default_factory=dict)
    extra_body: dict[str, Any] = field(default_factory=dict)
    scenario: str = ""                  # scenario provider script name/path
    # v0.8.0 multi-profile failover chain: named profiles in priority order.
    # On 429/5xx/timeout the router falls to the next; on a 400 safety
    # refusal it also falls but does NOT decrement the first profile's health.
    profiles: dict[str, LLMProfile] = field(default_factory=dict)
    chain: list[str] = field(default_factory=list)   # ordered profile names
    rotate: bool = False                # true: round-robin workers across the chain

    def resolved_base_url(self) -> str:
        url = normalize_base_url(self.base_url)
        if not url and self.provider == "openai":
            url = "https://api.openai.com/v1"
        if not url and self.provider == "anthropic":
            url = "https://api.anthropic.com"
        if not url and self.provider == "ollama":
            url = "http://127.0.0.1:11434/v1"
        return url

    def model_for(self, role: str) -> str:
        return self.role_models.get(role) or self.role_models.get("default") or self.model


@dataclass(slots=True)
class BudgetConfig:
    max_seconds: int = 1800
    max_llm_calls: int = 160
    max_tokens: int = 1_200_000
    max_tool_calls: int = 400
    max_steps_per_task: int = 18
    max_intents_per_reason: int = 3
    max_concurrency: int = 2
    max_total_intents: int = 40
    max_specialist_depth: int = 2


@dataclass(slots=True)
class SandboxConfig:
    backend: str = "local"              # local | docker | mock
    image: str = "kalilinux/kali-rolling"
    workdir: str = ""                   # resolved per-run when empty
    timeout: float = 120.0
    network: str = "bridge"             # bridge | none | host
    docker_binary: str = "docker"
    extra_args: list[str] = field(default_factory=list)
    max_output: int = 20000
    env: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True)
class ScopeConfig:
    authorized: bool = False
    targets: list[str] = field(default_factory=list)
    deny: list[str] = field(default_factory=list)
    allow_private: bool = True
    allow_loopback: bool = True
    max_rps: float = 3.0
    ports: list[int] = field(default_factory=lambda: [21, 22, 25, 53, 80, 110, 143, 443, 445,
                                                      3306, 3389, 5432, 6379, 8000, 8080, 8443, 8888, 9000])
    max_ports: int = 200
    # v0.8.0 noise governor: quiet/balanced/aggressive presets that override
    # max_rps and add per-host burst/in-flight/jitter/backoff controls.
    # An empty string (default) uses the classic max_rps-only behaviour.
    noise_profile: str = ""
    notes: str = ""


@dataclass(slots=True)
class SafetyConfig:
    approval: str = "auto"              # auto | ask | deny
    # v0.8.0 fine-grained approval rules: an ordered list of match/action
    # pairs evaluated before the blanket approval mode. Each rule is a dict
    # with "match" (tool:<name> | regex:<pattern> | argv:<prefix>) and
    # "action" ("allow" | "ask" | "deny") and optional "name" for audit.
    # The FIRST matching rule wins; if none match, the blanket mode applies.
    # Rules with action "allow" cannot override a "critical" risk tool.
    approval_rules: list[dict[str, str]] = field(default_factory=list)
    block_destructive: bool = True
    extra_blocked_patterns: list[str] = field(default_factory=list)
    redact_secrets: bool = True
    allow_public_targets: bool = True
    max_command_seconds: float = 120.0
    # Loot pipeline (v0.5.0): high-precision secret patterns in TOOL OUTPUT
    # (never in tool inputs) create one fact + one hint per evidence; values
    # are never copied into the fact/hint text or the event log.
    loot_hints: bool = True
    # v0.6.0: opt-in credential testing — requires BOTH this flag AND
    # safety.approval = "ask" to activate; per-host lockout counters.
    credential_testing: bool = False
    # v0.6.0: flag prompt-injection indicators in tool output as caution facts.
    injection_markers: bool = True
    # v0.9.0: webhook notification (feishu/dingtalk/wecom/slack/telegram/generic)
    notify_webhook_url: str = ""
    notify_provider: str = "generic"
    notify_chat_id: str = ""
    note: str = ""


@dataclass(slots=True)
class ServerConfig:
    host: str = "127.0.0.1"
    port: int = 8787
    auth_token: str = ""
    open_browser: bool = False
    cors_origin: str = ""


@dataclass(slots=True)
class EngineConfig:
    bootstrap: bool = True
    max_idle_rounds: int = 2
    retry_failed_tasks: int = 1
    require_finding_for_completion: bool = False
    language: str = "zh"


@dataclass(slots=True)
class AriaXConfig:
    name: str = "ARIA-X engagement"
    data_dir: str = "data"
    runs_dir: str = "runs"
    # Keys present in a config file that this version does not implement.
    # Surfaced by ``aria-x doctor`` instead of being dropped silently.
    unknown_keys: list[str] = field(default_factory=list)
    log_level: str = "INFO"
    llm: LLMConfig = field(default_factory=LLMConfig)
    budget: BudgetConfig = field(default_factory=BudgetConfig)
    sandbox: SandboxConfig = field(default_factory=SandboxConfig)
    scope: ScopeConfig = field(default_factory=ScopeConfig)
    safety: SafetyConfig = field(default_factory=SafetyConfig)
    server: ServerConfig = field(default_factory=ServerConfig)
    engine: EngineConfig = field(default_factory=EngineConfig)

    # -- loading ---------------------------------------------------------

    @classmethod
    def load(cls, path: str | Path | None = None, *,
             overrides: Mapping[str, Any] | None = None) -> "AriaXConfig":
        raw: dict[str, Any] = {}
        candidate = _find_config(path)
        if candidate is not None:
            raw = _read_config(candidate)
        cfg = cls.from_dict(raw)
        cfg.apply_env(os.environ)
        if overrides:
            cfg.merge(overrides)
        cfg.validate()
        return cfg

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "AriaXConfig":
        if not raw:
            return cls()
        if raw.get(_REDACTED_EXPORT_KEY) is True or (
            _REDACTED_EXPORT_KEY in raw and parse_bool(raw.get(_REDACTED_EXPORT_KEY))
        ):
            raise ConfigError(
                "refusing to load redacted public config export; "
                "use a real config file or save_private()"
            )
        cfg = cls()
        for key, value in raw.items():
            if key in {"llm", "budget", "sandbox", "scope", "safety", "server", "engine"}:
                section = getattr(cfg, key)
                if not isinstance(value, Mapping):
                    raise ConfigError(f"config section '{key}' must be a table/object")
                unknown = _apply_section(section, value)
                cfg.unknown_keys.extend(f"{key}.{name}" for name in unknown)
            elif key in _INTERNAL_FIELDS:
                continue  # derived state, never read from a config file
            elif hasattr(cfg, key):
                setattr(cfg, key, value)
            else:
                cfg.unknown_keys.append(str(key))
        return cfg

    def merge(self, raw: Mapping[str, Any]) -> None:
        for key, value in raw.items():
            if value is None:
                continue
            if key in {"llm", "budget", "sandbox", "scope", "safety", "server", "engine"} and isinstance(value, Mapping):
                unknown = _apply_section(getattr(self, key), value)
                self.unknown_keys.extend(f"{key}.{name}" for name in unknown)
            elif key in _INTERNAL_FIELDS:
                continue
            elif hasattr(self, key):
                setattr(self, key, value)
            else:
                self.unknown_keys.append(str(key))

    def apply_env(self, env: Mapping[str, str]) -> None:
        if env.get("ARIA_X_PROVIDER"):
            self.llm.provider = env["ARIA_X_PROVIDER"]
        if env.get("ARIA_X_BASE_URL"):
            self.llm.base_url = env["ARIA_X_BASE_URL"]
        if env.get("ARIA_X_API_KEY"):
            self.llm.api_key = env["ARIA_X_API_KEY"]
        if env.get("ARIA_X_MODEL"):
            self.llm.model = env["ARIA_X_MODEL"]
        if env.get("ARIA_X_DATA_DIR"):
            self.data_dir = env["ARIA_X_DATA_DIR"]
        if env.get("ARIA_X_AUTH_TOKEN"):
            self.server.auth_token = env["ARIA_X_AUTH_TOKEN"]
        if env.get("ARIA_X_LOG_LEVEL"):
            self.log_level = env["ARIA_X_LOG_LEVEL"]
        if env.get("ARIA_X_SANDBOX"):
            self.sandbox.backend = env["ARIA_X_SANDBOX"]
        if env.get("ARIA_X_APPROVAL"):
            self.safety.approval = env["ARIA_X_APPROVAL"]

    def validate(self) -> None:
        if str(self.llm.api_key or "").strip() == _REDACTED_SENTINEL:
            raise ConfigError("llm.api_key cannot be the redacted placeholder '***'")
        if str(self.server.auth_token or "").strip() == _REDACTED_SENTINEL:
            raise ConfigError("server.auth_token cannot be the redacted placeholder '***'")
        if self.llm.provider not in {"mock", "scenario", "openai", "anthropic", "ollama"}:
            raise ConfigError(f"unsupported llm.provider '{self.llm.provider}'")
        if self.llm.provider in {"openai", "anthropic"} and not self.llm.resolved_base_url():
            raise ConfigError("llm.base_url is required for remote providers")
        if self.llm.provider == "openai" and not self.llm.api_key and "localhost" not in self.llm.resolved_base_url() \
                and "127.0.0.1" not in self.llm.resolved_base_url():
            raise ConfigError("llm.api_key is required (or set ARIA_X_API_KEY)")
        if self.llm.provider == "anthropic":
            host = (urlsplit(self.llm.resolved_base_url()).hostname or "").strip().lower().rstrip(".")
            has_api_key = bool(str(self.llm.api_key or "").strip())
            has_custom_auth = _has_nonempty_auth_header(self.llm.extra_headers)
            if host == "api.anthropic.com" and not has_api_key and not has_custom_auth:
                raise ConfigError("llm.api_key is required for Anthropic (or set ARIA_X_API_KEY)")
        if self.sandbox.backend not in {"local", "docker", "mock"}:
            raise ConfigError(f"unsupported sandbox.backend '{self.sandbox.backend}'")
        if self.safety.approval not in {"auto", "ask", "deny"}:
            raise ConfigError("safety.approval must be auto|ask|deny")
        if self.scope.noise_profile and self.scope.noise_profile not in NOISE_PROFILES:
            raise ConfigError(f"scope.noise_profile must be one of {sorted(NOISE_PROFILES)} or empty")
        if self.budget.max_concurrency < 1:
            raise ConfigError("budget.max_concurrency must be >= 1")
        if self.scope.ports and self.scope.max_ports < len(self.scope.ports):
            self.scope.max_ports = len(self.scope.ports)
        self.data_dir = str(Path(self.data_dir).expanduser().resolve())
        self.runs_dir = str(Path(self.runs_dir).expanduser().resolve())

    # -- helpers ---------------------------------------------------------

    def require_authorization(self) -> None:
        if not self.scope.authorized:
            raise ConfigError(
                "refusing to start: scope.authorized is false. ARIA-X only operates on assets you are "
                "explicitly authorized to test (set scope.authorized = true after written approval)."
            )
        if not self.scope.targets:
            raise ConfigError("refusing to start: scope.targets is empty")

    def public_dict(self) -> dict[str, Any]:
        """Return an explicit allowlist of non-sensitive configuration fields."""
        return {
            "name": str(self.name),
            "data_dir": str(self.data_dir),
            "runs_dir": str(self.runs_dir),
            "log_level": str(self.log_level),
            "llm": {
                "provider": str(self.llm.provider),
                "base_url": sanitize_url_for_display(self.llm.base_url),
                "api_key": "***" if self.llm.api_key else "",
                "model": str(self.llm.model),
                "temperature": self.llm.temperature,
                "max_tokens": self.llm.max_tokens,
                "timeout": self.llm.timeout,
                "max_retries": self.llm.max_retries,
                "tool_mode": str(self.llm.tool_mode),
                "json_mode": bool(self.llm.json_mode),
                "role_models": dict(self.llm.role_models),
            },
            "budget": {
                "max_seconds": self.budget.max_seconds,
                "max_llm_calls": self.budget.max_llm_calls,
                "max_tokens": self.budget.max_tokens,
                "max_tool_calls": self.budget.max_tool_calls,
                "max_steps_per_task": self.budget.max_steps_per_task,
                "max_intents_per_reason": self.budget.max_intents_per_reason,
                "max_concurrency": self.budget.max_concurrency,
                "max_total_intents": self.budget.max_total_intents,
                "max_specialist_depth": self.budget.max_specialist_depth,
            },
            "sandbox": {
                "backend": str(self.sandbox.backend),
                "image": str(self.sandbox.image),
                "workdir": str(self.sandbox.workdir),
                "timeout": self.sandbox.timeout,
                "network": str(self.sandbox.network),
                "docker_binary": str(self.sandbox.docker_binary),
                "max_output": self.sandbox.max_output,
            },
            "scope": {
                "authorized": bool(self.scope.authorized),
                "targets": [sanitize_url_for_display(t) for t in self.scope.targets],
                "deny": [sanitize_url_for_display(d) for d in self.scope.deny],
                "allow_private": bool(self.scope.allow_private),
                "allow_loopback": bool(self.scope.allow_loopback),
                "max_rps": self.scope.max_rps,
                "noise_profile": str(self.scope.noise_profile),
                "ports": list(self.scope.ports),
                "max_ports": self.scope.max_ports,
            },
            "safety": {
                "approval": str(self.safety.approval),
                "approval_rules": list(self.safety.approval_rules),
                "block_destructive": bool(self.safety.block_destructive),
                "extra_blocked_patterns": list(self.safety.extra_blocked_patterns),
                "redact_secrets": bool(self.safety.redact_secrets),
                "allow_public_targets": bool(self.safety.allow_public_targets),
                "max_command_seconds": self.safety.max_command_seconds,
                "loot_hints": bool(self.safety.loot_hints),
                "credential_testing": bool(self.safety.credential_testing),
                "injection_markers": bool(self.safety.injection_markers),
                "notify_webhook_url": "[SET]" if self.safety.notify_webhook_url else "",
                "notify_provider": str(self.safety.notify_provider),
            },
            "server": {
                "host": str(self.server.host),
                "port": self.server.port,
                "auth_token": "***" if self.server.auth_token else "",
                "open_browser": bool(self.server.open_browser),
                "cors_origin": str(self.server.cors_origin),
            },
            "engine": {
                "bootstrap": bool(self.engine.bootstrap),
                "max_idle_rounds": self.engine.max_idle_rounds,
                "retry_failed_tasks": self.engine.retry_failed_tasks,
                "require_finding_for_completion": bool(self.engine.require_finding_for_completion),
                "language": str(self.engine.language),
            },
        }

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def export_public(self, path: str | Path) -> Path:
        """Write a shareable, redacted JSON snapshot to a new ``.json`` file (never overwrites)."""
        p = Path(path)
        if p.suffix.lower() != ".json":
            raise ConfigError(
                f"export_public() writes JSON and requires a '.json' path (got '{p.name}')"
            )
        if p.exists() or p.is_symlink():
            raise ConfigError(
                f"refusing to overwrite existing file '{p}'; choose a new '.json' filename "
                f"for export_public() (or use save_private() to update a reloadable config)"
            )
        p.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            _REDACTED_EXPORT_KEY: True,
            "_export_kind": "public_redacted",
            **self.public_dict(),
        }
        text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
        try:
            with p.open("x", encoding="utf-8") as fh:
                fh.write(text)
        except FileExistsError:
            raise ConfigError(
                f"refusing to overwrite existing file '{p}'; choose a new '.json' filename "
                f"for export_public() (or use save_private() to update a reloadable config)"
            ) from None
        return p

    def save(self, path: str | Path) -> Path:
        """Write a shareable redacted JSON export to a new ``.json`` file (never overwrites).

        Configs written by ``save()`` are marked as redacted exports and are
        rejected by ``AriaXConfig.load()``. Call ``save_private()`` explicitly
        to persist or update a reloadable local JSON configuration with
        owner-only ``0o600`` permissions.
        """
        return self.export_public(path)

    def save_private(self, path: str | Path) -> Path:
        """Persist a reloadable JSON configuration with owner-only ``0o600`` permissions."""
        if str(self.llm.api_key or "").strip() == _REDACTED_SENTINEL:
            raise ConfigError("refusing to save redacted placeholder '***' as llm.api_key")
        if str(self.server.auth_token or "").strip() == _REDACTED_SENTINEL:
            raise ConfigError("refusing to save redacted placeholder '***' as server.auth_token")
        p = Path(path)
        if p.suffix.lower() != ".json":
            raise ConfigError(
                f"save_private() writes JSON and requires a '.json' path (got '{p.name}')"
            )
        p.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self.to_dict(), indent=2, ensure_ascii=False) + "\n"
        tmp_path = p.parent / f".{p.name}.{secrets.token_hex(8)}.tmp"
        fd = os.open(str(tmp_path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            if hasattr(os, "fchmod"):
                os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fd = -1
                fh.write(payload)
                fh.flush()
            os.replace(tmp_path, p)
        except BaseException:
            if fd >= 0:
                try:
                    os.close(fd)
                except OSError:
                    pass
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise
        return p

    @property
    def db_path(self) -> Path:
        return Path(self.data_dir) / "aria-x.db"


# ---------------------------------------------------------------------------
# internals
# ---------------------------------------------------------------------------

def sanitize_url_for_display(raw: str) -> str:
    """Strip userinfo, query parameters, and fragments from URL-like strings."""
    text = str(raw or "").strip()
    if not text:
        return ""
    if "://" in text:
        try:
            parts = urlsplit(text)
            port = parts.port
        except ValueError:
            return ""
        if not parts.scheme or not parts.hostname:
            return ""
        host = parts.hostname
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        netloc = f"{host}:{port}" if port is not None else host
        return urlunsplit((parts.scheme, netloc, parts.path, "", ""))
    if any(ch in text for ch in ("@", "?", "#")):
        cleaned = text.split("#", 1)[0].split("?", 1)[0]
        if "@" in cleaned:
            cleaned = cleaned.rsplit("@", 1)[1]
        return cleaned.strip()
    return text


_SECTION_TYPES = {
    "llm": LLMConfig, "budget": BudgetConfig, "sandbox": SandboxConfig,
    "scope": ScopeConfig, "safety": SafetyConfig, "server": ServerConfig,
    "engine": EngineConfig,
}


def _coerce(value: Any, template: Any) -> Any:
    if isinstance(template, bool):
        return parse_bool(value)
    if isinstance(template, int) and not isinstance(template, bool):
        try:
            return int(value)
        except (TypeError, ValueError):
            return template
    if isinstance(template, float):
        try:
            return float(value)
        except (TypeError, ValueError):
            return template
    if isinstance(template, list):
        if isinstance(value, str):
            return [x.strip() for x in value.split(",") if x.strip()]
        return copy.deepcopy(list(value)) if isinstance(value, (list, tuple)) else copy.deepcopy(template)
    if isinstance(template, dict):
        return copy.deepcopy(dict(value)) if isinstance(value, Mapping) else copy.deepcopy(template)
    return value


def _has_nonempty_auth_header(headers: Mapping[str, Any] | None) -> bool:
    for key, value in (headers or {}).items():
        lk = str(key).strip().lower()
        val = str(value or "").strip()
        if lk == "x-api-key" and bool(val):
            return True
        if lk == "authorization" and bool(val):
            low = val.lower()
            if low.startswith(("bearer ", "bearer\t")):
                parts = val.split(None, 1)
                if len(parts) == 2 and bool(parts[1].strip()):
                    return True
    return False


def _apply_section(section: Any, values: Mapping[str, Any]) -> list[str]:
    """Apply known keys and return the names of keys this section does not have."""
    unknown: list[str] = []
    for key, value in values.items():
        if not hasattr(section, key):
            unknown.append(key)
            continue
        current = getattr(section, key)
        if key == "ports" or key == "targets" or key == "deny" or key == "extra_args":
            setattr(section, key, _coerce(value, current))
        else:
            setattr(section, key, _coerce(value, current))
    return unknown


def _find_config(path: str | Path | None) -> Path | None:
    if path:
        p = Path(path).expanduser()
        if p.is_file():
            return p
        raise ConfigError(f"config file not found: {p}")
    env_path = os.environ.get("ARIA_X_CONFIG")
    if env_path and Path(env_path).is_file():
        return Path(env_path)
    for candidate in ("configs/aria-x.toml", "aria-x.toml", "configs/aria-x.json", "aria-x.json"):
        p = Path(candidate)
        if p.is_file():
            return p
    return None


def _read_config(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix.lower() == ".json":
        data = json_loads(text, {})
        if not isinstance(data, dict):
            raise ConfigError(f"invalid JSON config: {path}")
        return data
    if _toml is None:
        raise ConfigError("TOML config requires Python 3.11+ (or use a .json config)")
    try:
        data = _toml.loads(text)
    except Exception as exc:  # tomllib.TOMLDecodeError
        raise ConfigError(f"invalid TOML config: {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"invalid TOML config: {path}")
    return data
