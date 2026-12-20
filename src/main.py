import asyncio
import sys
from core.config import stg, logger
from core.longpolling import run_polling
from core.webhook import run_webhook



async def main():
    if len(sys.argv) > 1 and sys.argv[1] == "collect":
        from bot.services.parser_runner import (
            run_parser_cycle,
        )
        try:
            if stg.RUN_MIGRATIONS:
                import subprocess

                subprocess.run(["alembic", "upgrade", "head"], check=True)
            await run_parser_cycle()
        finally:
            from bot.services import close_services
            from bot import bot
            from core.db.db import engine
            await close_services()
            await bot.session.close()
            await engine.dispose()
    elif stg.RUN_MODE == "web":
        await run_webhook()
    elif stg.RUN_MODE == "long":
        await run_polling()
    else:
        logger.info("Please, set the run mode in environment variables.") 


if __name__ == "__main__":
    asyncio.run(main())
