from alembic import context

from agentcrash.server.db import get_engine
from agentcrash.server.models import Base


def ours(_object, name, kind, _reflected, _compare_to) -> bool:
    """Leave LangGraph's checkpoint tables alone."""
    return not (kind == "table" and name.startswith("checkpoint"))


with get_engine().connect() as connection:
    context.configure(
        connection=connection, target_metadata=Base.metadata, include_object=ours,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()
