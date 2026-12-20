from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from core.config import stg


engine = create_async_engine(
    stg.DB_URL,
    connect_args=stg.DB_CONNECT_ARGS,
    pool_pre_ping=True,
)
async_session = async_sessionmaker(bind=engine, expire_on_commit=False)


async def get_session() -> AsyncSession:
    async with async_session() as ses:
        yield ses
