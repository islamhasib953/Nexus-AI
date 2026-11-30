"""Shared business memory vs personal memory.

Shared: orders, issues, shipments, invoices live in the SQL database; every role reads the same
current rows through its tools. `timeline` adds a per-order case timeline with customer-safe and
staff-only entries. Personal: `personal` keeps a per-user memory summary that only its owner can
read. `search` is the permitted, logged, rate-limited public web search for staff roles.
"""

from app.memory import models as models  # noqa: F401  (registers tables on the shared Base)
