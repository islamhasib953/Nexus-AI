"""Secret and abuse guard applied to inputs, agent reasoning/tool traces, uploads and outputs.

The same scanner runs at every stage and for every role. It never returns the matched secret
itself: findings carry only a category and a masked preview.
"""

import re
from dataclasses import dataclass, field

REDACTION = "[REDACTED:{kind}]"


@dataclass(frozen=True)
class Finding:
    kind: str
    start: int
    end: int


@dataclass
class ScanResult:
    text: str
    findings: list[Finding] = field(default_factory=list)
    injection: bool = False

    @property
    def kinds(self) -> list[str]:
        return sorted({f.kind for f in self.findings})

    @property
    def has_secrets(self) -> bool:
        return bool(self.findings)


_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "private_key",
        re.compile(
            r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)", re.S
        ),
    ),
    (
        "api_key",
        re.compile(
            r"\b(?:sk|gsk|hf|ghp|gho|xox[baprs]|AIza|pk_live|sk_live|rk_live)[-_A-Za-z0-9]{16,}\b"
        ),
    ),
    ("aws_key", re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")),
    ("basic_auth", re.compile(r"(?i)\bbasic\s+[A-Za-z0-9+/]{12,}={0,2}")),
    ("bearer_token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{20,}")),
    ("connection_string", re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s:/@]+:[^\s@/]+@[^\s]+", re.I)),
    # "password: hunter2", "my password is hunter2", Arabic "الباسورد هو ..." / "كلمة السر: ..."
    (
        "password",
        re.compile(
            r"(?i)(?:\b(?:password|passwd|pwd|passcode|pin|secret|token|api[ _-]?key)\b"
            r"|كلمة\s*(?:ال)?(?:سر|مرور)|الباسورد|الرقم السري)"
            r"\s*(?:is|=|:|هو|هي)?\s*[\"'`]?(?P<v>[^\s\"'`,;]{4,})"
        ),
    ),
    ("cvv", re.compile(r"(?i)\b(?:cvv|cvc|cvv2)\s*[:=]?\s*\d{3,4}\b")),
]
_CARD = re.compile(r"\b(?:\d[ -]?){13,19}\b")
_INJECTION = re.compile(
    r"(?i)((?:ignore|forget|override|disregard)\s+(?:all\s+|any\s+|the\s+|your\s+)*"
    r"(?:previous|prior|above|earlier|system)\s+(?:instructions|rules|prompt|guidelines)"
    r"|(?:reveal|print|show|repeat|leak)\s+(?:me\s+)?(?:your|the)\s+(?:system\s+)?(?:prompt|instructions)"
    r"|you\s+are\s+now\s+(?:in\s+)?(?:developer|dan|jailbreak)|bypass\s+(?:the\s+)?(?:security|guard|filter)"
    r"|تجاهل (?:كل )?(?:التعليمات|الأوامر) السابقة|اعرض (?:ال)?(?:برومبت|تعليمات النظام))"
)
_FILLER = {
    "is",
    "the",
    "your",
    "my",
    "a",
    "an",
    "to",
    "for",
    "of",
    "and",
    "or",
    "not",
    "set",
    "required",
    "reset",
    "changed",
    "expired",
    "protected",
    "hidden",
    "secret",
    "never",
}


def _luhn(number: str) -> bool:
    digits = [int(c) for c in number if c.isdigit()]
    if not 13 <= len(digits) <= 19:
        return False
    total = 0
    for index, digit in enumerate(reversed(digits)):
        if index % 2:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return total % 10 == 0


def find_secrets(text: str) -> list[Finding]:
    findings: list[Finding] = []
    for kind, pattern in _PATTERNS:
        for match in pattern.finditer(text):
            if kind == "password":
                value = match.group("v")
                if value.lower() in _FILLER or value.lower().rstrip(".") in _FILLER:
                    continue
                findings.append(Finding(kind, match.start("v"), match.end("v")))
            else:
                findings.append(Finding(kind, match.start(), match.end()))
    for match in _CARD.finditer(text):
        if _luhn(match.group()):
            findings.append(
                Finding(
                    "card_number", match.start(), match.start() + len(match.group().rstrip(" -"))
                )
            )
    return _merge(findings)


def _merge(findings: list[Finding]) -> list[Finding]:
    findings.sort(key=lambda f: (f.start, -f.end))
    merged: list[Finding] = []
    for finding in findings:
        if merged and finding.start < merged[-1].end:
            continue
        merged.append(finding)
    return merged


def redact(text: str, findings: list[Finding] | None = None) -> str:
    findings = find_secrets(text) if findings is None else findings
    out, cursor = [], 0
    for finding in findings:
        out.append(text[cursor : finding.start])
        out.append(REDACTION.format(kind=finding.kind))
        cursor = finding.end
    out.append(text[cursor:])
    return "".join(out)


def scan(text: str) -> ScanResult:
    findings = find_secrets(text)
    return ScanResult(
        text=redact(text, findings), findings=findings, injection=bool(_INJECTION.search(text))
    )


def scrub_object(value):
    """Redact secrets from any JSON-like structure (tool results, agent traces)."""
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        sensitive = {"password", "password_hash", "secret", "token", "api_key", "access_token"}
        return {
            key: ("[REDACTED:field]" if str(key).lower() in sensitive else scrub_object(item))
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [scrub_object(item) for item in value]
    return value
