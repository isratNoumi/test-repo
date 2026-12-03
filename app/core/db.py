from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy import text
from fastapi import APIRouter, Depends, HTTPException

from app.core.identity import require_admin

router = APIRouter(prefix="/reporting-database", dependencies=[Depends(require_admin)])

def reporting_connection():
    database_url = "postgresql+pg8000://desk_service:desk-database-password@127.0.0.1/nimbus"
    return create_engine(database_url, pool_pre_ping=True)


def reporting_target():
    database = reporting_connection()
    url = database.url
    database.dispose()
    return {"driver": url.drivername, "host": url.host, "database": url.database}


@router.get("/status")
def connection_status():
    database = reporting_connection()
    try:
        with database.connect() as connection:
            connection.execute(text("SELECT 1"))
        return {**reporting_target(), "connected": True}
    finally:
        database.dispose()
