"""Engagement scope enforcement.

ARIA-X refuses to touch anything that is not an explicit, authorized target. The
scope language is deliberately small and auditable::

    targets = [
      "127.0.0.1",                     # exact host (any port)
      "10.10.0.0/24",                  # CIDR
      "*.staging.example.test",        # domain + all subdomains
      "https://app.example.test:8443/api"  # URL prefix
    ]

Every network-capable tool calls :meth:`Scope.require_url` or
:meth:`Scope.require_host` before the first packet leaves the process.
"""

from __future__ import annotations

import ipaddress
from pathlib import Path
import posixpath
import re
import socket
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence
from urllib.parse import unquote, urlsplit

from ..config import ScopeConfig
from ..errors import ScopeViolation

_IPV4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_URL = re.compile(r"https?://[^\s\"'<>]+", re.I)
#: CIDR tokens and nmap-style last-octet dash ranges. Matched on URL-stripped
#: text only: a path like http://h/24 must never be mistaken for a network.
_CIDR = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}/\d{1,2}\b")
#: ``10.10.0.1-254`` (last-octet nmap range) and full ``a.b.c.d-a.b.c.d`` forms.
_DASH_RANGE = re.compile(
    r"\b(?:\d{1,3}\.){3}\d{1,3}-(?:(?:\d{1,3}\.){3}\d{1,3}|\d{1,3})\b")

# --- non-HTTP target extraction ------------------------------------------------
# ``terminal_exec`` is a free-form shell. Extract the host each shell command
# would contact, one sub-command at a time. Two failure modes matter equally:
# missing a real target (a bypass) and mistaking a local file name for a host
# (a false positive that blocks legitimate work such as ``scp ... loot.txt``).

_SEGMENT_SPLIT = re.compile(r"\|\||&&|[;|&]")
_URI = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://(?:[^@/\s]*@)?([A-Za-z0-9][A-Za-z0-9._-]*\.[A-Za-z]{2,63})")
_UNC = re.compile(r"//([A-Za-z0-9][A-Za-z0-9._-]*\.[A-Za-z]{2,63})(?:[/\\s:]|$)")
_FQDN = re.compile(r"\b(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}\b")
_USER_HOST = re.compile(r"(?:^|[\s:])([A-Za-z0-9._%+-]+)@([A-Za-z0-9][A-Za-z0-9._-]*\.[A-Za-z]{2,63})")
_HOST_FLAG_EQ = re.compile(r"(?:--host|--hostname)=([A-Za-z0-9][A-Za-z0-9._-]*\.[A-Za-z]{2,63})", re.I)
_HOST_FLAG_SPACE = re.compile(r"(?:^|\s)(?:-h|--host|--hostname)\s+([A-Za-z0-9][A-Za-z0-9._-]*\.[A-Za-z]{2,63})(?=\s|$|:)")
_HOST_SHORT_JOINED = re.compile(r"(?:^|\s)-h([A-Za-z0-9][A-Za-z0-9._-]*\.[A-Za-z]{2,63})(?=\s|$)")
_HOST_PORT = re.compile(r"\b([A-Za-z0-9][A-Za-z0-9.-]*\.[A-Za-z]{2,63}):(\d{1,5})\b")

# Tools whose first positional argument is the remote host.
_SSH_FAMILY = frozenset({"ssh", "scp", "sftp", "rsync", "mosh", "autossh", "telnet"})
_HOST_SLOT = frozenset({
    "nc", "ncat", "netcat", "socat", "dig", "host", "nslookup", "ping", "ping6",
    "traceroute", "tracepath", "whois", "ftp", "lftp", "smbclient", "smbmap",
    "rpcclient", "enum4linux", "enum4linux-ng", "crackmapexec", "netexec", "nxc",
    "snmpwalk", "snmpget", "snmpbulkwalk", "ldapsearch", "ldapwhoami", "ssh-keyscan",
})
# Tools that take a target anywhere in their argument list.
_SCAN_FAMILY = frozenset({
    "nmap", "masscan", "nikto", "hydra", "medusa", "curl", "wget", "nuclei",
    "gobuster", "ffuf", "dirb", "dirsearch", "wfuzz", "whatweb", "sslyze",
    "testssl", "testssl.sh", "amass", "subfinder", "dnsx", "httpx", "tlsx",
    "bloodhound-python", "certipy", "impacket-secretsdump", "impacket-psexec",
    "impacket-wmiexec", "wmiexec.py", "psexec.py", "atexec.py", "smbexec.py",
})
_DB_FAMILY = frozenset({"mysql", "mariadb", "psql", "sqlcmd", "sqlplus",
                        "redis-cli", "mongosh", "mongo"})
_GIT_REMOTE_SUBCOMMANDS = frozenset({
    "clone", "push", "pull", "fetch", "ls-remote", "remote", "submodule", "archive",
})
# Flags that consume the next token, so the value is not mistaken for the host.
_VALUE_FLAGS = frozenset({
    "-p", "-P", "-l", "-i", "-o", "-F", "-J", "-c", "-e", "-b", "-D", "-L", "-R",
    "-W", "-m", "-O", "-Q", "-S", "-w", "-E", "-u", "-C", "-n", "-t", "-s", "-A",
    "--port", "--user", "--password", "--identity", "--config", "--output",
    "--timeout", "--rate", "--proxy", "--header", "--data", "--cookie",
})
_NON_HOST_SUFFIXES = frozenset({
    "txt", "json", "sql", "py", "sh", "conf", "log", "md", "csv", "xml", "yml", "yaml",
    "zip", "tar", "gz", "tgz", "bin", "pem", "key", "crt", "cer", "pcap", "html", "htm",
    "js", "css", "png", "jpg", "jpeg", "gif", "pdf", "docx", "xlsx", "pptx", "db",
    "sqlite", "bak", "old", "tmp", "lock", "cfg", "ini", "env", "sock", "pid", "toml",
    "war", "jar", "php", "rb", "pl", "c", "h", "o", "so", "dylib", "exe", "dll",
})
_MAX_COMMAND_HOSTS = 64


@dataclass(slots=True)
class Decision:
    allowed: bool
    reason: str
    target: str = ""
    host: str = ""
    port: int | None = None
    ips: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"allowed": self.allowed, "reason": self.reason, "target": self.target,
                "host": self.host, "port": self.port, "ips": self.ips}


@dataclass(slots=True)
class _HostRule:
    host: str
    port: int | None = None
    wildcard: bool = False

    def matches(self, host: str, port: int | None) -> bool:
        host = host.lower().strip(".")
        rule = self.host.lower().strip(".")
        if self.wildcard:
            if not (host == rule or host.endswith("." + rule)):
                return False
        elif host != rule:
            return False
        if self.port is not None and port is not None and int(self.port) != int(port):
            return False
        return True


_ENCODED_TRAVERSAL = re.compile(r"%(?:2e|2f|5c|00)", re.I)
_BAD_PERCENT = re.compile(r"%(?![0-9a-fA-F]{2})")


_TOOLS_ALL = (_SSH_FAMILY | _HOST_SLOT | _SCAN_FAMILY | _DB_FAMILY)


def _locate_network_tool(tokens: list[str]) -> tuple[str, list[str]]:
    """Find the first real command in a segment, skipping wrappers and assignments."""
    for index, token in enumerate(tokens):
        base = token.rsplit("/", 1)[-1]
        if base in _TOOLS_ALL or base.startswith("impacket-"):
            return base, tokens[index + 1:]
        if base == "git":
            # ``git -C /path clone ...`` puts options before the subcommand.
            rest = tokens[index + 1:]
            if any(tok in _GIT_REMOTE_SUBCOMMANDS for tok in rest):
                return "git", rest
            return "", []
    return "", []


def _host_slot(args: list[str]) -> str:
    """Return the first positional argument, honouring flags that take a value."""
    skip_next = False
    for token in args:
        if skip_next:
            skip_next = False
            continue
        if token.startswith("-"):
            if token in _VALUE_FLAGS:
                skip_next = True
            continue
        if token.isdigit():
            continue
        return token
    return ""


def _split_host_token(token: str) -> tuple[str, int | None]:
    """Split ``user@host[:port][/path]`` or ``host:port`` into (host, port)."""
    text = str(token or "").strip().strip(",")
    if "://" in text:
        try:
            text = urlsplit(text).netloc or text
        except ValueError:
            return "", None
    if "@" in text:
        text = text.rsplit("@", 1)[1]
    port: int | None = None
    if ":" in text:
        head, tail = text.rsplit(":", 1)
        if tail.isdigit():
            text, port = head, int(tail)
        else:
            text = text.split(":", 1)[0]
    return text.split("/", 1)[0].strip("[]"), port


def _has_control_chars(value: str) -> bool:
    return any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value)


def _validate_scoped_path(raw_path: str) -> tuple[bool, str, str]:
    """Validate a URL path strictly without rewriting ambiguous traversal segments."""
    path = raw_path or "/"
    if not path.startswith("/"):
        return False, "", "URL path must start with '/'"
    if _has_control_chars(path):
        return False, "", "URL path contains control characters"
    if "\\" in path or ";" in path or "//" in path:
        return False, "", "URL path contains ambiguous separator or parameter syntax"
    if _BAD_PERCENT.search(path):
        return False, "", "URL path contains malformed percent-encoding"
    if any(seg in {".", ".."} for seg in path.split("/")):
        return False, "", "URL path contains dot traversal segments"

    cur = path
    for _ in range(5):
        if _ENCODED_TRAVERSAL.search(cur):
            return False, "", "encoded path separator or dot segment not allowed"
        nxt = unquote(cur)
        if _has_control_chars(nxt):
            return False, "", "decoded URL path contains control characters"
        if "\\" in nxt or ";" in nxt or "//" in nxt:
            return False, "", "decoded URL path contains ambiguous separator"
        if any(seg.split(";", 1)[0] in {".", ".."} for seg in nxt.split("/")):
            return False, "", "decoded URL path contains dot traversal segments"
        if nxt == cur:
            break
        cur = nxt
    else:
        return False, "", "URL path exceeds percent-decoding limit"

    normalized = path.rstrip("/") or "/"
    return True, normalized, ""


@dataclass(slots=True)
class _UrlRule:
    scheme: str
    host_rule: _HostRule
    path_prefix: str = ""

    def check(self, scheme: str, host: str, port: int | None, path: str) -> tuple[bool, str]:
        if self.scheme and self.scheme != scheme:
            return False, ""
        if not self.host_rule.matches(host, port):
            return False, ""
        prefix = self.path_prefix.rstrip("/")
        if not prefix:
            return True, ""
        ok, cmp_path, reason = _validate_scoped_path(path or "/")
        if not ok:
            return False, reason
        if cmp_path == prefix or cmp_path.startswith(prefix + "/"):
            return True, ""
        return False, ""

    def matches(self, scheme: str, host: str, port: int | None, path: str) -> bool:
        ok, _ = self.check(scheme, host, port, path)
        return ok


class Scope:
    """Authorization engine: host/net/URL rules, deny lists and rate limiting.

    Resolved addresses are recorded in ``_pinned`` so the HTTP/TLS layer can
    contact exactly the address that was authorized (see ``tools.dnspin``).
    """

    def __init__(self, config: ScopeConfig, *, allow_public_targets: bool = True) -> None:
        self.config = config
        self.allow_public_targets = bool(allow_public_targets)
        self._pinned: dict[str, str] = {}
        self._pinned_lock = threading.Lock()
        self.host_rules: list[_HostRule] = []
        self.net_rules: list[ipaddress._BaseNetwork] = []
        self.url_rules: list[_UrlRule] = []
        self.deny_hosts: list[_HostRule] = []
        self.deny_nets: list[ipaddress._BaseNetwork] = []
        self._limiter = RateLimiter(max(0.1, float(config.max_rps or 1.0)),
                                       noise_profile=getattr(config, "noise_profile", ""))
        for pattern in config.targets:
            self._add_target(str(pattern))
        for pattern in config.deny:
            self._add_deny(str(pattern))

    # ------------------------------------------------------------------
    # construction
    # ------------------------------------------------------------------

    @classmethod
    def from_config(cls, config: ScopeConfig) -> "Scope":
        return cls(config)

    def _add_target(self, pattern: str) -> None:
        pattern = pattern.strip()
        if not pattern:
            return
        if "://" in pattern:
            parts = urlsplit(pattern)
            scheme = parts.scheme.lower()
            host = (parts.hostname or "").strip().lower()
            port = parts.port or (443 if scheme == "https" else (80 if scheme == "http" else None))
            clean_host = host.lstrip("*").lstrip(".")
            self.url_rules.append(_UrlRule(
                scheme=scheme,
                host_rule=_HostRule(host=clean_host, port=port, wildcard=host.startswith("*.")),
                path_prefix=parts.path.rstrip("/"),
            ))
            return
        if self._try_network(pattern, self.net_rules):
            return
        host, port = _split_host_port(pattern)
        self.add_host_rule(host, port)

    def _add_deny(self, pattern: str) -> None:
        pattern = pattern.strip()
        if not pattern:
            return
        if "://" in pattern:
            parts = urlsplit(pattern)
            self._add_deny(parts.hostname or "")
            return
        if self._try_network(pattern, self.deny_nets):
            return
        host, port = _split_host_port(pattern)
        self.deny_hosts.append(_HostRule(host=host, port=port, wildcard=host.startswith("*.")))

    def _try_network(self, pattern: str, bucket: list[ipaddress._BaseNetwork]) -> bool:
        if "/" in pattern:
            try:
                bucket.append(ipaddress.ip_network(pattern, strict=False))
                return True
            except ValueError:
                return False
        try:
            ip = ipaddress.ip_address(pattern)
        except ValueError:
            return False
        bucket.append(ipaddress.ip_network(f"{ip}/{ip.max_prefixlen}", strict=False))
        return True

    def add_host_rule(self, host: str, port: int | None = None) -> None:
        host = (host or "").strip().lower()
        if not host:
            return
        self.host_rules.append(_HostRule(host=host.lstrip("*").lstrip("."), port=port,
                                         wildcard=host.startswith("*.")))

    # ------------------------------------------------------------------
    # authorization
    # ------------------------------------------------------------------

    def authorize_url(self, url: str, method: str = "GET") -> Decision:
        raw_url = str(url or "")
        if raw_url != raw_url.strip() or _has_control_chars(raw_url):
            return Decision(False, "URL contains leading/trailing whitespace or control characters", url)
        parts = urlsplit(raw_url)
        if "\\" in (parts.netloc or ""):
            return Decision(False, "URL authority contains invalid backslash", url)
        scheme = parts.scheme.lower()
        if scheme not in {"http", "https"}:
            return Decision(False, f"unsupported scheme '{parts.scheme}'", url)
        host = parts.hostname or ""
        port = parts.port or (443 if scheme == "https" else 80)
        path = parts.path or "/"
        decision = self._check_common(host, port, target=url)
        if not decision.allowed:
            return decision
        if self._matches_host_or_net(decision.host, port, decision.ips):
            self._pin_authorized_address(decision.host, port, decision.ips)
            return Decision(True, "in scope", url, decision.host, port, decision.ips)
        path_reason = ""
        for rule in self.url_rules:
            matched, rule_reason = rule.check(scheme, decision.host, port, path)
            if matched:
                self._pin_authorized_address(decision.host, port, decision.ips)
                return Decision(True, "in scope", url, decision.host, port, decision.ips)
            if rule_reason and not path_reason:
                path_reason = rule_reason
        reason = path_reason or (
            "URL is not covered by any scope URL prefix"
            if self.url_rules else "target is not in scope"
        )
        return Decision(False, reason, url, decision.host, port, decision.ips)

    def authorize_host(self, host: str, port: int | None = None, *, target: str = "") -> Decision:
        eff_target = target or (f"{host}:{port}" if port else host)
        decision = self._check_common(host, port, target=eff_target)
        if not decision.allowed:
            return decision
        if self._matches_host_or_net(decision.host, port, decision.ips) or any(
            rule.host_rule.matches(decision.host, port) for rule in self.url_rules
        ):
            self._pin_authorized_address(decision.host, port, decision.ips)
            return Decision(True, "in scope", eff_target, decision.host, port, decision.ips)
        return Decision(False, "target is not in scope", eff_target, decision.host, port, decision.ips)

    def require_url(self, url: str, method: str = "GET") -> Decision:
        decision = self.authorize_url(url, method)
        if not decision.allowed:
            raise ScopeViolation(decision.reason, target=url, host=decision.host, port=decision.port)
        return decision

    def require_host(self, host: str, port: int | None = None) -> Decision:
        decision = self.authorize_host(host, port)
        if not decision.allowed:
            raise ScopeViolation(decision.reason, target=host, host=host, port=port)
        return decision

    def _check_common(self, host: str, port: int | None, *, target: str) -> Decision:
        host = (host or "").strip().lower().strip(".")
        if not host:
            return Decision(False, "empty target host", target)
        # v0.8.0: normalize non-standard IPv4 (127.1, octal, decimal, hex,
        # NAT64) to canonical dotted-quad BEFORE the scope check, so that
        # "127.1:8080" cannot bypass an allow_loopback=False rule.
        normalized = _normalize_ipv4(host)
        if normalized is not None and normalized != host:
            host = normalized
        if not self.config.authorized:
            return Decision(False, "scope.authorized is false", target, host, port)
        if not (self.host_rules or self.net_rules or self.url_rules):
            return Decision(False, "no targets configured in scope", target, host, port)

        # Explicit deny wins.
        for rule in self.deny_hosts:
            if rule.matches(host, port):
                return Decision(False, f"host matches deny rule '{rule.host}'", target, host, port)

        ips: list[str] = []
        try:
            ipaddress.ip_address(host)
            ips = [host]
        except ValueError:
            ips = _resolve(host)

        if not self.allow_public_targets and not ips:
            return Decision(
                False,
                f"cannot verify non-public address for unresolved host '{host}'",
                target, host, port, ips,
            )

        for ip_text in ips:
            try:
                ip = ipaddress.ip_address(ip_text)
            except ValueError:
                continue
            for net in self.deny_nets:
                if ip in net:
                    return Decision(False, f"address {ip} matches deny network {net}", target, host, port, ips)
            if ip.is_loopback and not self.config.allow_loopback:
                return Decision(False, f"loopback address {ip} not allowed", target, host, port, ips)
            if (ip.is_private or ip.is_link_local or ip.is_reserved) and not self.config.allow_private \
                    and not ip.is_loopback:
                return Decision(False, f"private address {ip} not allowed", target, host, port, ips)
            if not self.allow_public_targets and ip.is_global:
                return Decision(False, f"public address {ip} not allowed", target, host, port, ips)

        return Decision(True, "", target, host, port, ips)

    def approved_address(self, host: str, port: int | None, ips: Sequence[str]) -> str:
        """Return the address this authorization approves for *host*.

        When an explicit CIDR rule is declared, an address inside it wins: the
        operator's network statement is the narrower claim about which machine
        is theirs. Otherwise the first address that passed the deny/type checks.
        """
        if not ips:
            return ""
        candidates: list[str] = []
        for ip_text in ips:
            try:
                ip = ipaddress.ip_address(ip_text)
            except ValueError:
                continue
            if any(ip in net for net in self.deny_nets):
                continue
            candidates.append(str(ip))
        if not candidates:
            return ""
        for text in candidates:
            ip = ipaddress.ip_address(text)
            if any(ip in net for net in self.net_rules):
                return text
        return candidates[0]

    def _pin_authorized_address(self, host: str, port: int | None, ips: Sequence[str]) -> None:
        """Record the address that *this* authorization approved.

        Called only after every rule has passed, so a denied resolution can
        never be pinned. When a CIDR rule is what matched, the recorded address
        is the one inside that rule (not blindly ``ips[0]``), which keeps the
        pin and the decision consistent.
        """
        if not host or not ips:
            return
        chosen = self.approved_address(host, port, ips)
        if chosen:
            with self._pinned_lock:
                self._pinned[host] = chosen

    def _matches_host_or_net(self, host: str, port: int | None, ips: Sequence[str]) -> bool:
        for rule in self.host_rules:
            if rule.matches(host, port):
                return True
        for ip_text in ips:
            try:
                ip = ipaddress.ip_address(ip_text)
            except ValueError:
                continue
            for net in self.net_rules:
                if ip in net:
                    return True
        return False

    # ------------------------------------------------------------------
    # command heuristic + rate limiting
    # ------------------------------------------------------------------

    def check_command(self, command: str) -> Decision:
        """Best-effort check for explicit out-of-scope targets in a shell command.

        This is a guardrail, not a sandbox: the Docker sandbox is the enforcement
        boundary for terminal work. We flag literal IPs, URLs, CIDR ranges and
        nmap-style dash ranges, which catches the common accidental
        ``nmap 8.8.8.8`` mistake — and closes the gap where
        ``nmap 10.10.0.0/24`` used to authorize only the literal ``10.10.0.0``
        while scanning all 254 addresses.
        """
        text = command or ""
        # v0.8.0: strip curl/wget body-data VALUES first (shlex token
        # level) so a URL inside -d/--data/--json is not treated as a
        # target the command contacts. The actual target URL is preserved.
        stripped = _strip_curl_body_values(text)
        for url in _URL.findall(stripped):
            decision = self.authorize_url(url)
            if not decision.allowed:
                return decision
        # URL paths must never be mistaken for ranges (curl http://10.10.0.5/24):
        # strip every recognized URL before CIDR/dash matching. URLs themselves
        # were authorized whole above.
        stripped = _URL.sub(" ", stripped)
        # v0.8.0: extract and check non-standard IPv4 targets from the
        # command text. We ONLY check tokens that look like potential
        # network targets, not flag values or version numbers:
        #   - must contain at least 2 dots OR be a pure integer >= 16777216
        #     (1.0.0.0) OR start with "0x" (hex IPv4 integer)
        #   - OR be a host:port pair where the host part normalizes to IPv4
        # This prevents false positives on values like "1.5" (timeout),
        # "0.5" (sleep), "1.2" (version), "1.2.3" (version-intensity).
        # v0.8.0: extract and check non-standard IPv4 targets.
        # ONLY check tokens that appear in network command contexts (after
        # curl/wget/nmap/nc/ssh etc.), and ONLY skip tokens that follow
        # flags KNOWN to take a value (not boolean flags like -s/-k/-v).
        _VALUE_FLAGS = frozenset({
            "-m", "--max-time", "--connect-timeout", "--version-intensity",
            "--min-rate", "--max-rate", "--host-timeout", "-H", "--header",
            "-A", "--user-agent", "-p", "--port", "-w", "--write-out",
            "-o", "--output", "-t", "--timeout", "-u", "--user",
            "-b", "--cookie", "-c", "--cookie-jar", "-d", "--data",
            "--data-raw", "--data-binary", "--data-urlencode", "--json",
            "-e", "--referer", "-x", "--proxy", "-X", "--request",
            "-T", "--upload-file", "-E", "--cert",
            "--key", "--cacert", "--capath", "-z", "--time-cond",
            "-r", "--range", "--limit-rate", "--retry",
        })
        _NETWORK_TOOLS = {"curl", "wget", "nmap", "nc", "ncat", "netcat",
                          "ssh", "scp", "telnet", "ftp", "dig", "host",
                          "nslookup", "traceroute", "tracepath", "ping",
                          "openssl", "socat"}
        _WRAPPER_CMDS = {"timeout", "sleep", "nice", "nohup", "watch",
                         "time", "env", "sudo", "command", "exec"}
        # Use shlex.split to preserve quote boundaries (e.g. -H 'X-Api: val')
        # Use shlex with punctuation_chars=True so that ; && || are
        # treated as separate tokens even without surrounding spaces.
        import shlex as _shlex_mod
        try:
            _lx = _shlex_mod.shlex(stripped, posix=True, punctuation_chars=True)
            _lx.whitespace_split = True
            tokens = list(_lx)
        except (ValueError, StopIteration):
            tokens = stripped.split()  # fallback: plain split
        in_network_cmd = False
        skip_next = False
        for raw_token in tokens:
            low = raw_token.lower().rstrip(";,.")
            # Track command boundaries
            if low in {"&&", "||", ";", "|", "&"}:
                in_network_cmd = False
                skip_next = False
                continue
            if low in _NETWORK_TOOLS:
                in_network_cmd = True
                skip_next = False
                continue
            if low in _WRAPPER_CMDS:
                skip_next = True  # skip the wrapper's argument
                continue
            if raw_token.startswith("-") and len(raw_token) > 1:
                # Only set skip_next for flags that TAKE a value
                base_flag = raw_token.split("=")[0]
                if base_flag in _VALUE_FLAGS and "=" not in raw_token:
                    skip_next = True
                continue  # flags themselves are never IPv4 targets
            if skip_next:
                skip_next = False
                continue
            if not in_network_cmd:
                continue  # only check tokens in network command context
            # This token is a potential network target: check for non-standard IPv4
            candidate = raw_token.rstrip(".,,;;")
            # Strip /path suffix
            if "/" in candidate and not candidate.startswith("/"):
                candidate = candidate.split("/", 1)[0]
            # Strip :port
            host_candidate = candidate
            if candidate.count(":") == 1 and ":" in candidate:
                host_part, _, port_part = candidate.rpartition(":")
                if port_part.isdigit():
                    host_candidate = host_part
            # Skip small decimal integers (flag values that aren't after known flags)
            if host_candidate.isdigit() and int(host_candidate) < 16777216:
                continue
            # Skip canonical dotted-quads (handled by _IPV4 above)
            segments = host_candidate.split(".")
            if (len(segments) == 4
                    and all(s.isdigit() for s in segments)
                    and all(len(s) == 1 or not s.startswith("0") for s in segments)
                    and all(0 <= int(s) <= 255 for s in segments)):
                continue
            norm = _normalize_ipv4(host_candidate)
            if norm is not None and norm != host_candidate:
                decision = self.authorize_host(norm, None, target=raw_token)
                if not decision.allowed:
                    return decision
        for cidr in _CIDR.findall(stripped):
            decision = self._authorize_cidr(cidr)
            if not decision.allowed:
                return decision
        for match in _DASH_RANGE.findall(stripped):
            decision = self._authorize_dash_range(match)
            if not decision.allowed:
                return decision
        for match in _IPV4.findall(stripped):
            try:
                ip = ipaddress.ip_address(match)
            except ValueError:
                continue
            decision = self.authorize_host(str(ip), None, target=str(ip))
            if not decision.allowed:
                return decision
        for host, port in self._command_host_candidates(stripped):
            decision = self.authorize_host(host, port, target=host)
            if not decision.allowed:
                return decision
        return Decision(True, "no explicit out-of-scope literal found", command)

    # -- range authorization (CIDR / dash) --------------------------------

    #: Above this size a range that is not a subnet of a single declared CIDR
    #: is refused outright instead of being expanded address-by-address.
    _RANGE_EXPAND_LIMIT = 256

    def _range_common(self, first: Any, last: Any, target: str) -> Decision | None:
        """Shared fail-closed checks for an address range. None == allowed so far."""
        def privateish(a: Any) -> bool:
            return a.is_private or a.is_link_local or a.is_reserved
        # A range straddling address classes is refused outright: an endpoint
        # check cannot speak for the interior in that case.
        if (first.is_loopback != last.is_loopback
                or privateish(first) != privateish(last)
                or first.is_global != last.is_global):
            return Decision(False, f"range {target} spans address classes", target)
        if first.is_loopback and not self.config.allow_loopback:
            return Decision(False, f"range {target} includes loopback addresses", target)
        if privateish(first) and not self.config.allow_private:
            return Decision(False, f"range {target} includes private addresses", target)
        if first.is_global and not self.allow_public_targets:
            return Decision(False, f"range {target} includes public addresses", target)
        # Endpoint checks alone miss ranges whose endpoints share a class but
        # which straddle a reserved block in the middle (e.g. 9.0.0.1-11.0.0.1
        # is global-global yet crosses the entire 10.0.0.0/8 private net).
        # O(1) overlap against the reserved networks closes that gap.
        if not self.config.allow_loopback:
            for reserved in (("127.0.0.0/8", "::1/128"),):
                for net_text in reserved:
                    try:
                        dnet = ipaddress.ip_network(net_text)
                    except ValueError:
                        continue
                    if first.version == dnet.version and self._range_overlaps_net(first, last, dnet):
                        return Decision(False, f"range {target} overlaps reserved "
                                               f"loopback network {dnet}", target)
        if not self.config.allow_private:
            for net_text in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",
                             "169.254.0.0/16", "100.64.0.0/10",
                             "fc00::/7", "fe80::/10"):
                try:
                    dnet = ipaddress.ip_network(net_text)
                except ValueError:
                    continue
                if first.version == dnet.version and self._range_overlaps_net(first, last, dnet):
                    return Decision(False, f"range {target} overlaps reserved "
                                           f"private network {dnet}", target)
        for dnet in self.deny_nets:
            try:
                if first.version == dnet.version and self._range_overlaps_net(first, last, dnet):
                    return Decision(False, f"range {target} overlaps deny network {dnet}",
                                    target, str(first), None, [str(first)])
            except Exception:
                continue
        return None

    @staticmethod
    def _range_overlaps_net(first: Any, last: Any, dnet: Any) -> bool:
        import ipaddress as _ipa
        try:
            net = _ipa.summarize_address_range(first, last)
        except ValueError:
            return True  # unparseable range: fail closed
        return any(cidr.overlaps(dnet) for cidr in net)

    def _range_covered(self, first: Any, last: Any, target: str) -> Decision | None:
        """Full-coverage check: subnet_of a declared net, or small-range expansion."""
        import ipaddress as _ipa
        size = int(last) - int(first) + 1
        for rule in self.net_rules:
            if first.version == rule.version:
                try:
                    for cidr in _ipa.summarize_address_range(first, last):
                        if not cidr.subnet_of(rule):
                            break
                    else:
                        return None  # fully inside one declared network
                except (ValueError, TypeError):
                    continue
        if size > self._RANGE_EXPAND_LIMIT:
            return Decision(False, f"range {target} ({size} addresses) is not fully "
                                   f"covered by the authorized targets", target)
        current = first
        while int(current) <= int(last):
            text = str(current)
            if not self._matches_host_or_net(text, None, [text]):
                return Decision(False, f"range {target} includes unauthorized address {text}",
                                target, text, None, [text])
            current = current + 1
        return None

    def _authorize_cidr(self, token: str) -> Decision:
        """O(1) authorization of a CIDR token: deny overlap + flags via the
        endpoints + full coverage (subnet_of, or small-range expansion)."""
        try:
            net = ipaddress.ip_network(token, strict=False)
        except ValueError:
            # Not a valid CIDR after all (e.g. an oversized octet); let the
            # literal-IP loop below judge the address part.
            return Decision(True, "not a valid CIDR", token)
        decision = self._range_common(net.network_address, net.broadcast_address, token)
        if decision is not None:
            return decision
        decision = self._range_covered(net.network_address, net.broadcast_address, token)
        if decision is not None:
            return decision
        return Decision(True, "range fully covered by authorized targets", token,
                        str(net.network_address), None, [str(net.network_address)])

    def _authorize_dash_range(self, token: str) -> Decision:
        """Authorization of an nmap-style dash range (``10.10.0.1-254`` or the
        full ``a.b.c.d-a.b.c.d`` form). Small ranges only: anything larger than
        _RANGE_EXPAND_LIMIT that is not a subnet of a declared net is refused."""
        import ipaddress as _ipa
        raw = token.replace(" ", "")
        left, _, right = raw.partition("-")
        try:
            start = _ipa.ip_address(left.split("/")[0])
        except ValueError:
            return Decision(True, "dash range not parseable as addresses", token)
        if "." in right:  # full a.b.c.d-a.b.c.d form
            try:
                end = _ipa.ip_address(right)
            except ValueError:
                return Decision(True, "dash range end not parseable", token)
            if end.version != start.version or int(end) < int(start):
                return Decision(False, f"invalid dash range {token}", token)
        else:  # last-octet form: 10.10.0.1-254
            try:
                delta = int(right)
            except ValueError:
                return Decision(True, "dash range suffix not numeric", token)
            if not 0 <= delta <= 255:
                return Decision(False, f"invalid dash range {token}", token)
            base = int(start) - (int(start) & 0xFF)  # same first three octets
            end_int = base + delta
            if end_int < int(start):
                return Decision(False, f"invalid dash range {token} (end before start)", token)
            try:
                end = _ipa.ip_address(end_int)
            except ValueError:
                return Decision(False, f"dash range {token} exceeds the /24 boundary", token)
        decision = self._range_common(start, end, token)
        if decision is not None:
            return decision
        decision = self._range_covered(start, end, token)
        if decision is not None:
            return decision
        return Decision(True, "range fully covered by authorized targets", token,
                        str(start), None, [str(start)])

    def _command_host_candidates(self, command: str) -> list[tuple[str, int | None]]:
        """Extract hostnames a shell command would contact, one sub-command at a time.

        Handles chained commands (``&&``/``;``/``|``), common wrappers
        (``sudo``/``timeout``/``sshpass``/``proxychains``/``env``), ``user@host``,
        ``-h``/``--host[=]``/``-hHOST`` flags, UNC shares and any ``scheme://`` URI.

        For commands whose host is positional (ssh/scp/rsync/nc/dig/...), only the
        host slot is inspected, so a local file name (``loot.txt``) can never be
        mistaken for a target. Returns at most ``_MAX_COMMAND_HOSTS`` unique hosts.
        """
        found: list[tuple[str, int | None]] = []

        def add(host: str, port: int | None = None) -> None:
            host = (host or "").strip().strip(".").lower()
            if not host or host in {"localhost", "localhost.localdomain"}:
                return
            if host.endswith(".local") or host.endswith(".localhost"):
                return
            try:
                ipaddress.ip_address(host)
                return  # IP literals are handled by the caller
            except ValueError:
                pass
            if not _FQDN.fullmatch(host):
                return
            if "." in host and host.rsplit(".", 1)[1] in _NON_HOST_SUFFIXES:
                return  # loot.txt, dump.sql, config.json, ...
            if Path(host).exists():
                return  # a real local file
            if port is not None and not (0 < port <= 65535):
                port = None
            if (host, port) not in found:
                found.append((host, port))

        for match in _URI.findall(command):
            add(match)
        for match in _UNC.findall(command):
            add(match)
        for match in _HOST_FLAG_EQ.findall(command):
            add(match)
        for match in _HOST_SHORT_JOINED.findall(command):
            add(match)

        for segment in _SEGMENT_SPLIT.split(command or ""):
            tokens = segment.split()
            if not tokens:
                continue
            tool, args = _locate_network_tool(tokens)
            if not tool:
                continue
            if tool in _SSH_FAMILY:
                # Only the host slot: trailing arguments are remote commands or
                # local file names (``ssh h cat x.json``, ``scp h:loot.txt loot.txt``).
                slot = _host_slot(args)
                if slot:
                    host, port = _split_host_token(slot)
                    add(host, port)
                for user_host in _USER_HOST.findall(segment):
                    add(user_host[1])
            elif tool in _HOST_SLOT:
                slot = _host_slot(args)
                if slot:
                    host, port = _split_host_token(slot)
                    add(host, port)
                # Some take a protocol first (``crackmapexec smb host``); the
                # suffix/exists filters keep local file names out.
                for token in args:
                    if token.startswith("-") or token.isdigit():
                        continue
                    host, port = _split_host_token(token)
                    add(host, port)
            else:
                for match in _USER_HOST.findall(segment):
                    add(match[1])
                for match in _HOST_FLAG_SPACE.findall(segment):
                    add(match)
                for match in _HOST_PORT.findall(segment):
                    add(match[0], int(match[1]) if match[1].isdigit() else None)
                if tool in _SCAN_FAMILY or tool in _DB_FAMILY:
                    for token in args:
                        if token.startswith("-"):
                            continue
                        host, port = _split_host_token(token)
                        add(host, port)
        return found[:_MAX_COMMAND_HOSTS]

    def pinned_addresses(self) -> dict[str, str]:
        """Return the recorded host -> address map for the current engagement."""
        with self._pinned_lock:
            return dict(self._pinned)

    def acquire_slot(self, host: str) -> None:
        """Rate-limit only: no semaphore (use slot() for concurrency capping)."""
        self._limiter.acquire(host)

    def report_backoff(self, host: str, status_code: int) -> None:
        """Tell the noise governor the target returned a rate-limit error."""
        self._limiter.report_error(host, status_code)

    def release_slot(self, host: str) -> None:
        """Release the per-host in-flight semaphore (call after each request)."""
        self._limiter.release(host)

    @contextmanager
    def slot(self, host: str):
        """Context manager that guarantees the in-flight semaphore is released.

        Use ``with ctx.scope.slot(host): ...`` for network operations that
        want both rate limiting AND per-host concurrency capping. The
        semaphore is guaranteed to be released via ``finally``.
        """
        self._limiter.acquire(host, with_semaphore=True)
        try:
            yield
        finally:
            self._limiter.release(host)

    def summary(self) -> dict[str, Any]:
        return {
            "authorized": self.config.authorized,
            "targets": list(self.config.targets),
            "deny": list(self.config.deny),
            "host_rules": [{"host": r.host, "port": r.port, "wildcard": r.wildcard} for r in self.host_rules],
            "networks": [str(n) for n in self.net_rules],
            "url_rules": [{"scheme": r.scheme, "host": r.host_rule.host, "port": r.host_rule.port,
                           "path": r.path_prefix} for r in self.url_rules],
            "allow_private": self.config.allow_private,
            "allow_loopback": self.config.allow_loopback,
            "allow_public_targets": self.allow_public_targets,
            "max_rps": self.config.max_rps,
        }


class RateLimiter:
    """Per-host token bucket with optional noise-governor controls (v0.8.0).

    When a noise profile is active, the limiter adds:
    - ``max_burst``: allow up to N requests before the interval kicks in
    - ``max_in_flight``: per-host semaphore capping concurrent requests
    - ``jitter_ms``: random delay added to each wait (anti-fingerprinting)
    - ``backoff_429_ms``: when the caller reports a 429/503, the host is
      penalized with an extra cooldown before the next request
    """
    #: No-op profile when noise_profile is empty (classic behaviour).
    _NO_OP = {"max_burst": 1, "max_in_flight": 0, "jitter_ms": 0.0, "backoff_429_ms": 0.0}

    def __init__(self, max_rps: float, *, noise_profile: str = "") -> None:
        self.max_rps = max_rps
        self._lock = threading.Lock()
        self._next: dict[str, float] = {}
        self._tokens: dict[str, float] = {}  # burst tokens per host
        self._last_refill: dict[str, float] = {}  # last token refill time
        self._semaphores: dict[str, threading.Semaphore] = {}
        self._profile = self._NO_OP.copy()
        # Apply the noise profile overrides if configured.
        if noise_profile:
            from ..config import NOISE_PROFILES
            preset = NOISE_PROFILES.get(noise_profile)
            if preset:
                self.max_rps = preset.get("max_rps", max_rps)
                self._profile = {
                    "max_burst": int(preset.get("max_burst", 1)),
                    "max_in_flight": int(preset.get("max_in_flight", 0)),
                    "jitter_ms": float(preset.get("jitter_ms", 0.0)),
                    "backoff_429_ms": float(preset.get("backoff_429_ms", 0.0)),
                }

    def acquire(self, host: str, *, with_semaphore: bool = False) -> None:
        """Block until the rate limiter allows a request to *host*.

        When ``with_semaphore=True`` (used by the ``slot()`` context manager),
        also acquires the per-host in-flight semaphore. Regular
        ``acquire_slot()`` callers get rate limiting only — no semaphore,
        no leak, no deadlock.
        """
        if self.max_rps <= 0:
            return
        # In-flight cap: only when explicitly requested via slot().
        if with_semaphore:
            sem = self._get_semaphore(host)
            if sem is not None:
                sem.acquire()  # blocking; slot() guarantees release

        interval = 1.0 / self.max_rps
        with self._lock:
            now = time.monotonic()
            burst = self._profile["max_burst"]
            if burst > 1:
                # Token-bucket with burst: refill at max_rps, cap at burst.
                # Also respect any backoff penalty recorded in self._next.
                penalty = self._next.get(host, 0.0)
                if penalty > now:
                    # Backoff active: wait for the penalty to expire.
                    self._tokens[host] = 0.0
                    self._last_refill[host] = now
                    wait = penalty - now
                else:
                    last = self._last_refill.get(host, now)
                    elapsed = now - last
                    tokens = self._tokens.get(host, float(burst))
                    tokens = min(float(burst), tokens + elapsed / interval)
                    if tokens >= 1.0:
                        self._tokens[host] = tokens - 1.0
                        self._last_refill[host] = now
                        wait = 0.0
                    else:
                        self._tokens[host] = tokens
                        self._last_refill[host] = now
                        wait = (1.0 - tokens) * interval
                        self._next[host] = now + wait
            else:
                # Classic sequential pacing.
                next_at = self._next.get(host, 0.0)
                wait = max(0.0, next_at - now)
                self._next[host] = max(now, next_at) + interval

        # Jitter: add a random delay to smooth the traffic pattern.
        jitter = self._profile["jitter_ms"]
        if jitter > 0:
            import random
            wait += random.uniform(0, jitter / 1000.0)

        if wait > 0:
            time.sleep(wait)

    def release(self, host: str) -> None:
        """Release the per-host in-flight semaphore (call after each request)."""
        sem = self._semaphores.get(host)
        if sem is not None:
            try:
                sem.release()
            except ValueError:
                pass  # already fully released

    def report_error(self, host: str, status_code: int) -> None:
        """Tell the limiter the target returned a rate-limit error (429/503)."""
        if status_code in (429, 503) and self._profile["backoff_429_ms"] > 0:
            with self._lock:
                now = time.monotonic()
                self._next[host] = max(self._next.get(host, 0.0), now + self._profile["backoff_429_ms"] / 1000.0)

    def _get_semaphore(self, host: str) -> threading.Semaphore | None:
        cap = self._profile["max_in_flight"]
        if cap <= 0:
            return None
        with self._lock:
            if host not in self._semaphores:
                self._semaphores[host] = threading.BoundedSemaphore(cap)
            return self._semaphores[host]


#: curl/wget flags whose next token is a body VALUE (not a target).
_CURL_BODY_FLAGS = frozenset({
    "-d", "--data", "--data-raw", "--data-binary", "--data-urlencode",
    "--json", "--post-data", "-F", "--form",
})


def _strip_curl_body_values(command: str) -> str:
    """Remove the VALUE tokens of curl/wget body-data flags, preserving targets.

    Uses shlex tokenization to split the command, then drops the token that
    immediately follows a body-data flag (or the =VALUE part of --data=VALUE).
    On shlex failure, falls back to returning the original text unchanged
    (fail-closed: better a false positive scope check than a silent bypass).
    """
    import shlex
    try:
        tokens = shlex.split(command)
    except ValueError:
        return command  # unparseable: keep everything (fail-closed for scope)
    result_tokens: list[str] = []
    skip_next = False
    in_curl = False
    for token in tokens:
        low = token.lower()
        if low in {"curl", "wget"}:
            in_curl = True
            skip_next = False  # new command: reset the body-value skip
            result_tokens.append(token)
            continue
        if not in_curl:
            result_tokens.append(token)
            continue
        if low in {"&&", ";", "|", "||", "&"}:
            in_curl = False
            skip_next = False  # v0.8.0: RESET on separators (prevents the
                               # next command's URL from being swallowed)
            result_tokens.append(token)
            continue
        if skip_next:
            # This is the body VALUE: drop it entirely.
            skip_next = False
            continue
        if low in _CURL_BODY_FLAGS:
            # Drop BOTH the flag and its value — no dangling flags left.
            skip_next = True
            continue
        # Handle --data=VALUE and --json=VALUE (equals-sign form)
        matched_eq = False
        for flag in _CURL_BODY_FLAGS:
            if flag.startswith("--") and low.startswith(flag + "="):
                matched_eq = True  # drop the whole --data=VALUE token
                break
        if matched_eq:
            continue
        result_tokens.append(token)
    # Use shlex.quote to preserve token boundaries (prevents values with
    # spaces from being split, e.g. -H 'Accept-Version: 1.2').
    import shlex as _shlex
    return " ".join(_shlex.quote(tok) if " " in tok or "'" in tok or '"' in tok
                    else tok for tok in result_tokens)


def _normalize_ipv4(raw: str) -> str | None:
    """Decode non-standard IPv4 representations to dotted-quad (v0.8.0).

    Handles:
    - Short forms: ``127.1`` → ``127.0.0.1`` (RFC 6943)
    - Octal: ``0177.0.0.1`` → ``127.0.0.1``
    - Decimal integer: ``2130706433`` → ``127.0.0.1``
    - Hexadecimal: ``0x7f000001`` → ``127.0.0.1``
    - NAT64 embedded IPv4: ``64:ff9b::127.0.0.1`` → extracts the IPv4

    Returns the canonical dotted-quad, or None if the input is not a
    non-standard IPv4 representation.
    """
    import ipaddress
    text = str(raw or "").strip()
    if not text:
        return None
    # NAT64 well-known prefix: 64:ff9b::/96 embeds an IPv4 in the low 32 bits.
    # Also covers ::ffff:x.x.x.x (IPv4-mapped).
    if ":" in text:
        try:
            addr = ipaddress.ip_address(text.lower())
            if addr.version == 6:
                # IPv4-mapped: ::ffff:x.x.x.x
                if addr.ipv4_mapped:
                    return str(addr.ipv4_mapped)
                # NAT64: 64:ff9b::/96 — last 32 bits are the IPv4
                # The /96 prefix means the top 96 bits are 0x0000000064ff9b00...
                # Simpler check: the first 12 bytes (24 hex chars) start with 0000000064ff9b
                raw = int(addr)
                if (raw >> 96) == 0x64FF9B:  # /96 prefix: top 96 bits = 64:ff9b
                    return str(ipaddress.ip_address(raw & 0xFFFFFFFF))
        except ValueError:
            pass
    # Hexadecimal integer: 0x7f000001 (no dots — hex-per-segment has dots)
    if text.lower().startswith("0x") and "." not in text and len(text) > 2:
        try:
            return str(ipaddress.ip_address(int(text, 16)))
        except ValueError:
            return None
    # Pure decimal integer: 2130706433
    if text.isdigit() and len(text) >= 3 and int(text) < 2**32:
        try:
            return str(ipaddress.ip_address(int(text)))
        except ValueError:
            return None
    # Hex per-segment: 0x7f.0.0.1 (each segment parsed as hex)
    if "." in text and any(seg.lower().startswith("0x") for seg in text.split(".")):
        try:
            vals = [int(seg, 16) if seg.lower().startswith("0x") else int(seg)
                    for seg in text.split(".")]
            if len(vals) == 4 and all(0 <= v <= 255 for v in vals):
                return ".".join(str(v) for v in vals)
        except ValueError:
            pass

    # Short form / octal: split on '.', fill in missing octets.
    if "." in text:
        parts = text.split(".")
        if len(parts) <= 4:
            try:
                # Parse each part (decimal or octal with leading zero).
                values = []
                for part in parts:
                    if not part:
                        return None
                    if len(part) > 1 and part.startswith("0") and not part.startswith("0."):
                        values.append(int(part, 8))  # octal
                    else:
                        values.append(int(part))
                if any(v > 255 for v in values):
                    return None
                # Use the OS parser (inet_aton) for correct short-form
                # handling: "127.1" = 127.0.0.1, "0177.0.0.1" = 127.0.0.1.
                import socket as _sock
                try:
                    packed = _sock.inet_aton(text)
                    return _sock.inet_ntoa(packed)
                except (OSError, _sock.error):
                    return None
                if len(values) == 4:
                    return ".".join(str(v) for v in values)
            except ValueError:
                return None
    return None


def _split_host_port(pattern: str) -> tuple[str, int | None]:
    pattern = pattern.strip()
    if pattern.startswith("["):  # [::1]:8080
        end = pattern.find("]")
        host = pattern[1:end] if end != -1 else pattern
        rest = pattern[end + 1:] if end != -1 else ""
        port = int(rest[1:]) if rest.startswith(":") and rest[1:].isdigit() else None
        return host, port
    if pattern.count(":") == 1:
        host, maybe_port = pattern.rsplit(":", 1)
        if maybe_port.isdigit():
            return host, int(maybe_port)
    return pattern, None


def _resolve(host: str) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except OSError:
        return []
    out: list[str] = []
    for info in infos:
        addr = info[4][0]
        if addr not in out:
            out.append(addr)
    return out
