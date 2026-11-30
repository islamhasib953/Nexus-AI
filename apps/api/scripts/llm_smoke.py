"""Live LLM smoke test (free Groq models). Never prints secrets.

    GROQ_API_KEY=... MODEL_PROVIDER=groq uv run python scripts/llm_smoke.py

Runs the analyzer (JSON) and writer (prose) agents through the real chat pipeline in English and
Arabic and checks that ModelUsage rows were recorded for a real (non-mock) provider.
"""

import sys
from pathlib import Path as _P

sys.path.insert(0, str(_P(__file__).resolve().parents[1]))
import tempfile
from pathlib import Path

from app.core.config import Settings
from app.main import create_app
from app.persistence.models import ModelUsage
from app.retail.seed import seed_demo
from fastapi.testclient import TestClient
from sqlalchemy import select

PW = "Nexus#Demo2026"
PROMPTS = [
    ("en", "What is your return policy for damaged items?"),
    ("ar", "ما هي سياسة الاسترجاع للمنتجات التالفة؟"),
    ("ar", "أهلاً، عايز أعرف حالة طلبي"),
]


def main() -> int:
    settings = Settings(
        database_url=f"sqlite:///{Path(tempfile.mkdtemp()) / 'smoke.db'}",
        identity_provider="local",
        chat_engine="pipeline",
    )
    if settings.model_provider == "mock":
        print("Set MODEL_PROVIDER=groq and GROQ_API_KEY first.")
        return 2
    print(
        f"provider={settings.model_provider} primary={settings.llm_primary_model_id} "
        f"fallbacks={settings.llm_fallback_model_ids} "
        f"paid_fallback={settings.llm_allow_paid_fallback}"
    )
    failures = 0
    with TestClient(create_app(settings)) as client:
        with client.app.state.database.session_factory() as db:
            seed_demo(db, client.app.state.documents)
        r = client.post(
            "/api/v1/auth/login", json={"email": "ana.customer@example.test", "password": PW}
        )
        headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
        for lang, text in PROMPTS:
            conv = client.post("/api/v1/conversations", json={}, headers=headers).json()["id"]
            run = client.post(
                f"/api/v1/conversations/{conv}/runs", json={"content": text}, headers=headers
            ).json()
            stream = client.get(run["events_url"], headers=headers).text
            detail = client.get(f"/api/v1/conversations/{conv}", headers=headers).json()
            answer = detail["messages"][-1]["content"]
            has_arabic = any("\u0600" <= c <= "\u06ff" for c in answer)
            ok = "run_completed" in stream and bool(answer)
            lang_ok = has_arabic == (lang == "ar")
            failures += 0 if ok else 1
            status = ("OK" if lang_ok else "OK-but-WRONG-LANGUAGE") if ok else "FAIL"
            print(f"\n[{lang}] {status} Q: {text}\nA: {answer[:400]}")
        with client.app.state.database.session_factory() as db:
            rows = db.scalars(select(ModelUsage)).all()
        providers = sorted({(u.provider, u.model_id) for u in rows})
        print(f"\nmodel calls recorded: {len(rows)} via {providers}")
        if not rows or any(u.provider == "mock" for u in rows):
            failures += 1
    print("SMOKE", "PASSED" if failures == 0 else f"FAILED ({failures})")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
