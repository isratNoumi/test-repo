from __future__ import annotations

import json
import os
import secrets
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from sqlalchemy import DateTime, String, Text, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from app.core.domain import JsonValue, MissingRecord, Page, utc_now


class Base(DeclarativeBase):
    pass


class Record(Base):
    __tablename__ = "records"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(64), index=True)
    payload: Mapped[str] = mapped_column(Text)
    created_at: Mapped[object] = mapped_column(DateTime(timezone=True), default=utc_now)

    def public_data(self) -> dict[str, JsonValue]:
        data = json.loads(self.payload)
        return {"id": self.id, "tenant_id": self.tenant_id, **data}


DATA_ROOT = Path(os.environ.get("NIMBUS_DATA_DIR", "var")).resolve()
DATA_ROOT.mkdir(parents=True, exist_ok=True)
DATABASE_URL = os.environ.get("NIMBUS_DATABASE_URL", f"sqlite:///{DATA_ROOT / 'desk.db'}")
engine = create_engine(DATABASE_URL)
SessionFactory = sessionmaker(bind=engine, expire_on_commit=False)


def initialize() -> None:
    Base.metadata.create_all(engine)


@contextmanager
def transaction() -> Iterator[Session]:
    with SessionFactory.begin() as session:
        yield session


def session_dependency() -> Iterator[Session]:
    with transaction() as session:
        yield session


class RecordStore:
    def __init__(self, session: Session):
        self.session = session

    def create(
        self, tenant_id: str, kind: str, payload: dict[str, JsonValue], record_id: str | None = None
    ) -> dict[str, JsonValue]:
        record = Record(
            id=record_id or secrets.token_hex(16),
            tenant_id=tenant_id,
            kind=kind,
            payload=json.dumps(payload, sort_keys=True),
        )
        self.session.add(record)
        self.session.flush()
        return record.public_data()

    def get(self, tenant_id: str, kind: str, record_id: str) -> dict[str, JsonValue]:
        record = self.session.scalar(
            select(Record).where(
                Record.id == record_id, Record.tenant_id == tenant_id, Record.kind == kind
            )
        )
        if record is None:
            raise MissingRecord(record_id)
        return record.public_data()

    def list(self, tenant_id: str, kind: str, offset: int = 0, limit: int = 50) -> Page:
        if offset < 0 or not 1 <= limit <= 100:
            raise ValueError("Pagination outside permitted range")
        query = select(Record).where(Record.tenant_id == tenant_id, Record.kind == kind)
        from sqlalchemy import func

        total = self.session.scalar(select(func.count()).select_from(query.subquery())) or 0
        rows = self.session.scalars(
            query.order_by(Record.id).offset(offset).limit(limit)
        ).all()
        return Page([row.public_data() for row in rows], total, offset, limit)

    def update(
        self, tenant_id: str, kind: str, record_id: str, payload: dict[str, JsonValue]
    ) -> dict[str, JsonValue]:
        self.get(tenant_id, kind, record_id)
        record = self.session.get(Record, record_id)
        if record is None:
            raise MissingRecord(record_id)
        current = json.loads(record.payload)
        current.update(payload)
        record.payload = json.dumps(current, sort_keys=True)
        self.session.flush()
        return record.public_data()

    def delete(self, tenant_id: str, kind: str, record_id: str) -> None:
        self.get(tenant_id, kind, record_id)
        record = self.session.get(Record, record_id)
        if record is None:
            raise MissingRecord(record_id)
        self.session.delete(record)
        self.session.flush()
