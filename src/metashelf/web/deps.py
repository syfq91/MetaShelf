"""Request dependencies.

MetaShelf has no built-in authentication (deploy on a trusted LAN or behind
an authenticating reverse proxy). The session dependency commits on clean
handler exit and rolls back on exception, so services flush and the route
boundary owns the transaction.
"""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    """Yield an async DB session; commit on success, roll back on error."""
    session_factory = request.app.state.session_factory
    async with session_factory() as session:
        try:
            yield session
        except Exception:  # noqa: BLE001
            await session.rollback()
            raise
        await session.commit()


DbSession = Annotated[AsyncSession, Depends(get_db)]
