from sqlalchemy import select
from sqlalchemy.orm import Session

from app.policy.defaults import DEFAULT_SETTINGS
from app.policy.models import PolicySetting


def get_setting(db: Session, org: str | None, key: str) -> float:
    if org:
        row = db.get(PolicySetting, (org, key))
        if row is not None:
            return row.value
    else:
        row = db.scalar(select(PolicySetting).where(PolicySetting.key == key))
        if row is not None:
            return row.value
    return DEFAULT_SETTINGS[key]


def egp_per_usd(db: Session, org: str | None) -> float:
    return get_setting(db, org, "egp_per_usd")


def set_setting(db: Session, org: str, key: str, value: float) -> None:
    row = db.get(PolicySetting, (org, key))
    if row is None:
        db.add(PolicySetting(organization_id=org, key=key, value=value))
    else:
        row.value = value
