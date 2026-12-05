"""Register existing development impacts as read in the in-app inbox."""

import argparse
import asyncio
import sys

from pymongo.errors import PyMongoError

from app.core.config import Settings
from app.core.database import create_mongo_client
from app.services.impacts import record_impact_notification
from app.services.topology import COREPAY_PROJECT_ID


async def backfill(settings: Settings, project_id: str) -> int:
    inserted = 0
    async with create_mongo_client(settings.mongodb_uri) as mongo:
        database = mongo[settings.mongodb_db_name]
        if not await database.projects_topology.find_one({"slug": project_id}, {"_id": 1}):
            raise RuntimeError("El proyecto no existe en Atlas de desarrollo.")
        async with database.dependency_impacts.find({"project_id": project_id}) as cursor:
            async for impact in cursor:
                inserted += await record_impact_notification(database, impact, historical=True)
    return inserted


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", default=COREPAY_PROJECT_ID)
    args = parser.parse_args()
    settings = Settings.from_environment()
    if not settings.mongodb_uri or settings.mongodb_db_name != "syncpulse_dev":
        print("Configura Atlas de desarrollo en .env.", file=sys.stderr)
        return 2
    try:
        count = asyncio.run(backfill(settings, args.project))
    except RuntimeError as error:
        print(error, file=sys.stderr)
        return 1
    except (PyMongoError, OSError, ValueError):
        print("No se pudo completar la carga histórica de notificaciones en Atlas.", file=sys.stderr)
        return 1
    print(f"Notificaciones históricas agregadas como leídas en {args.project}: {count}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
