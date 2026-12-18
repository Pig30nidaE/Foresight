from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession


async def activity_page(db: AsyncSession, stmt, page: int, page_size: int):
    offset = (page - 1) * page_size
    rows = (await db.execute(
        stmt.add_columns(func.count().over().label("_total")).offset(offset).limit(page_size)
    )).all()
    if rows:
        total = rows[0]._total
    elif offset:
        total = await db.scalar(stmt.order_by(None).with_only_columns(func.count(), maintain_column_froms=True))
    else:
        total = 0
    return rows, total
