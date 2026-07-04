"""Imports every component's models module so they all register on Base.metadata / the shared
mapper registry, regardless of which component an entrypoint's own import chain happens to
reach first.

app/main.py never needed this explicitly -- importing every component's router transitively
imports every models.py already. Anything that runs ORM operations WITHOUT going through
app.main (an ARQ worker task, an Alembic revision) does need it: without it, a model whose
ForeignKey("other_table.id") points at a table nothing else imported raises
`NoReferencedTableError` the first time SQLAlchemy configures its mappers -- a bug that only
surfaces at runtime, in whichever process hits it first (discovered via the invoice OCR worker,
which imports only components/invoices -> components/documents, never touching
branches/users/vendors/approvals).

Import this module for its side effects wherever that risk exists, e.g.:
    from app.core import model_registry  # noqa: F401
"""
from __future__ import annotations

from app.components.approvals import models as _approvals_models  # noqa: F401
from app.components.audit import models as _audit_models  # noqa: F401
from app.components.branches import models as _branches_models  # noqa: F401
from app.components.documents import models as _documents_models  # noqa: F401
from app.components.invoices import models as _invoices_models  # noqa: F401
from app.components.users import models as _users_models  # noqa: F401
from app.components.vendors import models as _vendors_models  # noqa: F401
