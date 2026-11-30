"""Create the schema and load demo data: `uv run python scripts/seed_demo.py`."""

from app.core.config import get_settings
from app.main import create_app
from app.retail.seed import seed_demo

application = create_app(get_settings())
application.state.database.create_schema()
with application.state.database.session_factory() as db:
    print(seed_demo(db, application.state.documents))
