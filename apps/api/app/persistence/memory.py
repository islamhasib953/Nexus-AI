import re
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.persistence.models import UserMemory


class MemoryService:
    """Manages Long-Term Memory across conversations for each user."""

    NAME_PATTERNS = [
        re.compile(r"(?:اسمي|أنا\s+اسمي|انا\s+اسمي|اسمي\s+هو)\s+([^\s,;.!?]+)", re.I),
        re.compile(
            r"(?:my\s+name\s+is|i\s+am\s+called|call\s+me)\s+([a-zA-Z\u0600-\u06FF]+)", re.I
        ),
    ]

    ROLE_PATTERNS = [
        re.compile(r"(?:أعمل\s+(?:كـ|ك|في)?|وظيفتي\s+هي)\s+([^\s,;.!?]+)", re.I),
        re.compile(r"(?:i\s+work\s+as|my\s+job\s+is)\s+([a-zA-Z\u0600-\u06FF\s]+)", re.I),
    ]

    PREFERENCE_PATTERNS = [
        re.compile(r"(?:أفضل|افضل|احب|أحب)\s+([^\n,;.!?]+)", re.I),
        re.compile(r"(?:i\s+prefer|my\s+preference\s+is)\s+([^\n,;.!?]+)", re.I),
    ]

    @classmethod
    def get_user_memories(cls, db: Session, organization_id: str, user_id: str) -> list[UserMemory]:
        return list(
            db.scalars(
                select(UserMemory)
                .where(
                    UserMemory.organization_id == organization_id,
                    UserMemory.user_id == user_id,
                )
                .order_by(UserMemory.updated_at.desc())
            ).all()
        )

    @classmethod
    def format_memory_context(cls, db: Session, organization_id: str, user_id: str) -> str:
        memories = cls.get_user_memories(db, organization_id, user_id)
        if not memories:
            return ""
        lines = [f"- {m.key}: {m.value}" for m in memories]
        return "User profile & persistent memories:\n" + "\n".join(lines)

    @classmethod
    def save_memory(
        cls,
        db: Session,
        *,
        organization_id: str,
        user_id: str,
        key: str,
        value: str,
        conversation_id: str | None = None,
        confidence: float = 1.0,
    ) -> UserMemory:
        existing = db.scalar(
            select(UserMemory).where(
                UserMemory.organization_id == organization_id,
                UserMemory.user_id == user_id,
                UserMemory.key == key,
            )
        )
        if existing:
            existing.value = value
            existing.confidence = confidence
            existing.source_conversation_id = conversation_id
            existing.updated_at = datetime.now(UTC)
            db.flush()
            return existing

        new_mem = UserMemory(
            organization_id=organization_id,
            user_id=user_id,
            key=key,
            value=value,
            confidence=confidence,
            source_conversation_id=conversation_id,
        )
        db.add(new_mem)
        db.flush()
        return new_mem

    @classmethod
    def extract_and_save(
        cls,
        db: Session,
        *,
        organization_id: str,
        user_id: str,
        conversation_id: str,
        text: str,
    ) -> list[UserMemory]:
        saved = []
        # Check Name
        for pattern in cls.NAME_PATTERNS:
            match = pattern.search(text)
            if match:
                name = match.group(1).strip()
                if name and len(name) < 50:
                    saved.append(
                        cls.save_memory(
                            db,
                            organization_id=organization_id,
                            user_id=user_id,
                            key="name",
                            value=name,
                            conversation_id=conversation_id,
                        )
                    )
                break

        # Check Role
        for pattern in cls.ROLE_PATTERNS:
            match = pattern.search(text)
            if match:
                role = match.group(1).strip()
                if role and len(role) < 100:
                    saved.append(
                        cls.save_memory(
                            db,
                            organization_id=organization_id,
                            user_id=user_id,
                            key="role",
                            value=role,
                            conversation_id=conversation_id,
                        )
                    )
                break

        # Check Preference
        for pattern in cls.PREFERENCE_PATTERNS:
            match = pattern.search(text)
            if match:
                pref = match.group(1).strip()
                if pref and 3 < len(pref) < 120:
                    saved.append(
                        cls.save_memory(
                            db,
                            organization_id=organization_id,
                            user_id=user_id,
                            key="preference",
                            value=pref,
                            conversation_id=conversation_id,
                        )
                    )
                break

        return saved
