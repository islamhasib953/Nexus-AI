"""Every profile the web login can send must exist; an unknown one is a 4xx, never a 500."""

from pathlib import Path

from app.core.auth import DEV_PROFILES
from app.core.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient

WEB_SRC = Path(__file__).resolve().parents[2] / "web" / "src"


def client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(Settings(database_url=f"sqlite:///{tmp_path / 'p.db'}")))


def test_every_dev_profile_can_start_a_session(tmp_path: Path) -> None:
    with client(tmp_path) as c:
        for profile in DEV_PROFILES:
            res = c.post("/api/v1/auth/dev/session", json={"profile": profile})
            assert res.status_code == 200, (profile, res.text)


def test_unknown_profile_is_a_client_error(tmp_path: Path) -> None:
    with client(tmp_path) as c:
        res = c.post("/api/v1/auth/dev/session", json={"profile": "admin"})
        assert 400 <= res.status_code < 500


def test_web_never_sends_a_profile_the_api_lacks() -> None:
    sent = set()
    for path in WEB_SRC.rglob("*.ts*"):
        text = path.read_text(encoding="utf-8")
        for marker in ("dev/session",):
            if marker in text:
                import re

                sent |= set(re.findall(r'profile\s*[:=]\s*"(\w+)"', text))
    assert sent <= set(DEV_PROFILES), sent - set(DEV_PROFILES)
