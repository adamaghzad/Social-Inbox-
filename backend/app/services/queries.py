from sqlalchemy import cast, exists, func, select
from sqlalchemy.dialects.postgresql import JSONB
from ..models import Message


def category_predicate(db, category_id):
    if db.bind.dialect.name == "postgresql":
        return cast(Message.labels, JSONB).contains([{"id": category_id}])
    labels = func.json_each(Message.labels).table_valued("key", "value")
    return exists(select(1).select_from(labels).where(func.json_extract(labels.c.value, "$.id") == category_id))
