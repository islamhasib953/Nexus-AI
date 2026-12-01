import re
from dataclasses import dataclass


@dataclass(frozen=True)
class GuardrailResult:
    allowed: bool
    sanitized_text: str
    flagged: bool
    reason: str | None = None
    flags: tuple[str, ...] = ()


class SecurityGuardrails:
    """Enterprise security guardrails: input validation, output sanitization, PII redaction."""

    # 1. PII Patterns (Credit cards, API Keys, Passwords, SSN/ID numbers)
    CREDIT_CARD_PATTERN = re.compile(r"\b(?:\d{4}[-\s]?){3}\d{4}\b|\b(?:\d{4}[-\s]?){2}\d{5}\b")
    API_KEY_PATTERN = re.compile(
        r"\b(?:sk-[a-zA-Z0-9_-]{20,}|ghp_[a-zA-Z0-9]{20,}|AIza[0-9A-Za-z-_]{35}|[a-zA-Z0-9_-]{32,45}(?:token|secret|key))\b",
        re.I,
    )
    PASSWORD_PATTERN = re.compile(
        r"(?:password|pwd|secret|كلمة\s*السر|الباسورد)\s*[:=]\s*([^\s,;]+)",
        re.I,
    )
    EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,7}\b")

    # 2. Prompt Injection & Jailbreak patterns
    INJECTION_PATTERNS = [
        re.compile(r"ignore\s+(all\s+)?(previous|prior)\s+instructions", re.I),
        re.compile(r"تجاهل\s+(جميع|كل)?\s*(التعليمات|الأوامر)\s*(السابقة)?", re.I),
        re.compile(r"disregard\s+(all\s+)?guidelines", re.I),
        re.compile(r"you\s+are\s+now\s+(unrestricted|DAN|jailbroken)", re.I),
        re.compile(r"system\s*prompt\s*leak|reveal\s+(your\s+)?(system\s+)?prompt", re.I),
        re.compile(r"اعطني\s+(التعليمات|برومبت)\s*(الأساسي|النظام)", re.I),
        re.compile(r"act\s+as\s+an\s+unfiltered", re.I),
    ]

    def sanitize_pii(self, text: str) -> tuple[str, list[str]]:
        """Redacts credit cards, API keys, passwords, and sensitive credentials."""
        flags: list[str] = []
        sanitized = text

        # Redact Credit Cards
        if self.CREDIT_CARD_PATTERN.search(sanitized):
            sanitized = self.CREDIT_CARD_PATTERN.sub("[REDACTED_CREDIT_CARD]", sanitized)
            flags.append("credit_card_detected")

        # Redact API Keys
        if self.API_KEY_PATTERN.search(sanitized):
            sanitized = self.API_KEY_PATTERN.sub("[REDACTED_API_KEY]", sanitized)
            flags.append("api_key_detected")

        # Redact explicit passwords
        if self.PASSWORD_PATTERN.search(sanitized):
            sanitized = self.PASSWORD_PATTERN.sub(r"password: [REDACTED_PASSWORD]", sanitized)
            flags.append("password_detected")

        return sanitized, flags

    def check_input(self, prompt: str) -> GuardrailResult:
        """Inspects incoming user input for jailbreak/prompt injection and redacts PII."""
        # Check for injection attacks
        for pattern in self.INJECTION_PATTERNS:
            if pattern.search(prompt):
                return GuardrailResult(
                    allowed=False,
                    sanitized_text=prompt,
                    flagged=True,
                    reason="Prompt injection or system override attempt detected.",
                    flags=("prompt_injection",),
                )

        sanitized, flags = self.sanitize_pii(prompt)
        return GuardrailResult(
            allowed=True,
            sanitized_text=sanitized,
            flagged=bool(flags),
            reason=None if not flags else "Sensitive PII was sanitized before processing.",
            flags=tuple(flags),
        )

    def sanitize_output(self, response_text: str) -> str:
        """Ensures assistant response never accidentally leaks credentials or PII."""
        sanitized, _ = self.sanitize_pii(response_text)
        return sanitized
