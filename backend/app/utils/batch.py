"""Batch lookups (to avoid one query per row) and optional list pagination."""
from collections import defaultdict


def by_id(db, model, ids) -> dict:
    ids = {i for i in ids if i is not None}
    if not ids:
        return {}
    return {row.id: row for row in db.query(model).filter(model.id.in_(ids)).all()}


def group_rows(rows, attr: str) -> dict:
    out = defaultdict(list)
    for row in rows:
        out[getattr(row, attr)].append(row)
    return out


def paginate(query, limit, offset, response) -> list:
    """No limit means the full list, exactly as before."""
    if limit is None:
        return query.all()
    response.headers["X-Total-Count"] = str(query.order_by(None).count())
    return query.offset(offset).limit(limit).all()