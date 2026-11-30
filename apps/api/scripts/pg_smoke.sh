set -e
cd /downloads/Nexus-AI/apps/api
rm -rf /tmp/pgdata
/tmp/pgv/bin/python -c "
import pgserver,time
s=pgserver.get_server('/tmp/pgdata'); print('up',flush=True); time.sleep(110)" > /tmp/pg.log 2>&1 &
sleep 25
export DATABASE_URL='postgresql+psycopg://postgres:@/postgres?host=/tmp/pgdata'
export IDENTITY_PROVIDER=local DEV_AUTH_SECRET=smoke-secret-smoke-secret-smoke-1234 EMBEDDING_PROVIDER=hash EMBEDDING_DIMENSIONS=128
uv run alembic upgrade head 2>&1 | tail -3
PYTHONPATH=. uv run python scripts/seed_demo.py 2>&1 | tail -3
uv run python - <<'PY' 2>&1 | tail -15
from fastapi.testclient import TestClient
from app.main import create_app
c=TestClient(create_app())
r=c.post('/api/v1/auth/login',json={'email':'ana.customer@example.test','password':'Nexus#Demo2026'}); print(r.status_code)
h={'Authorization':'Bearer '+r.json()['access_token']}
cv=c.post('/api/v1/conversations',json={'title':'t'},headers=h).json()
run=c.post(f"/api/v1/conversations/{cv['id']}/runs",json={'content':'show my orders'},headers=h); print(run.status_code)
print(c.get(f"/api/v1/conversations/{cv['id']}",headers=h).json()['messages'][-1]['content'][:300])
PY
wait
