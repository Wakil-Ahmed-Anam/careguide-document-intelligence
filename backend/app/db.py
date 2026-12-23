"""Database models, SQLite WAL configuration, safe migrations, and FTS5 helpers."""

import os
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import (
    Column,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
    event as sa_event,
    inspect,
    text,
)
from sqlalchemy.orm import declarative_base, relationship, sessionmaker

ROOT = Path(__file__).resolve().parents[2]
STORE = Path(os.getenv("UPLOAD_DIR", str(ROOT / "storage"))).resolve()
STORE.mkdir(parents=True, exist_ok=True)

DB_URL = os.getenv("DATABASE_URL", f"sqlite:///{STORE / 'documents.db'}")
IS_SQLITE = DB_URL.startswith("sqlite")

engine = create_engine(
    DB_URL,
    connect_args={"check_same_thread": False, "timeout": 15} if IS_SQLITE else {},
    pool_pre_ping=True,
)

if IS_SQLITE:
    @sa_event.listens_for(engine, "connect")
    def _configure_sqlite(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA busy_timeout=5000;")
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.close()

Session = sessionmaker(bind=engine, expire_on_commit=False)
Base = declarative_base()


class Document(Base):
    __tablename__ = "documents"

    id = Column(String, primary_key=True)
    filename = Column(String, nullable=False)
    file_type = Column(String, default="unknown", index=True)
    file_size_bytes = Column(Integer, default=0)
    sha256 = Column(String, nullable=False, index=True)

    status = Column(String, default="queued", index=True)
    progress = Column(Float, default=0.0)
    page_count = Column(Integer, default=0)
    pages_processed = Column(Integer, default=0)
    sheet_count = Column(Integer, default=0)
    is_scanned = Column(Integer, default=0)
    ocr_pages = Column(Integer, default=0)
    extraction_method = Column(String, default="heuristic")
    duplicate_of = Column(String, nullable=True)

    created_at = Column(String, index=True)
    updated_at = Column(String)

    extracted_text = Column(Text, default="")
    data_json = Column(Text, default="{}")
    issues_json = Column(Text, default="[]")
    confidence_json = Column(Text, default="{}")

    error = Column(Text, default="")
    duration_ms = Column(Float, default=0.0)
    attempts = Column(Integer, default=0)

    history = relationship(
        "History",
        back_populates="document",
        cascade="all, delete-orphan",
        order_by="History.id",
    )
    line_items = relationship(
        "InvoiceLineItem",
        back_populates="document",
        cascade="all, delete-orphan",
        order_by="InvoiceLineItem.line_index",
    )


class InvoiceLineItem(Base):
    __tablename__ = "invoice_line_items"

    id = Column(Integer, primary_key=True, autoincrement=True)
    document_id = Column(
        String,
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    line_index = Column(Integer, default=0)
    description = Column(Text, default="")
    quantity = Column(Float, nullable=True)
    unit_price = Column(Float, nullable=True)
    amount = Column(Float, nullable=True)
    currency = Column(String, nullable=True)

    document = relationship("Document", back_populates="line_items")


class History(Base):
    __tablename__ = "processing_history"

    id = Column(Integer, primary_key=True, autoincrement=True)
    document_id = Column(
        String,
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    timestamp = Column(String)
    event = Column(String)
    detail = Column(Text, default="")

    document = relationship("Document", back_populates="history")


FTS_AVAILABLE = False


def _migrate_sqlite_columns():
    """Safely add new columns to an existing SQLite documents table."""
    if not IS_SQLITE:
        return
    inspector = inspect(engine)
    if "documents" not in inspector.get_table_names():
        return
    existing = {col["name"] for col in inspector.get_columns("documents")}
    additions = {
        "file_type": "TEXT DEFAULT 'unknown'",
        "file_size_bytes": "INTEGER DEFAULT 0",
        "progress": "REAL DEFAULT 0.0",
        "page_count": "INTEGER DEFAULT 0",
        "pages_processed": "INTEGER DEFAULT 0",
        "sheet_count": "INTEGER DEFAULT 0",
        "is_scanned": "INTEGER DEFAULT 0",
        "ocr_pages": "INTEGER DEFAULT 0",
        "extraction_method": "TEXT DEFAULT 'heuristic'",
        "duplicate_of": "TEXT",
        "confidence_json": "TEXT DEFAULT '{}'",
    }
    with engine.begin() as conn:
        for col, ddl in additions.items():
            if col not in existing:
                conn.execute(text(f"ALTER TABLE documents ADD COLUMN {col} {ddl}"))


def _init_fts5():
    """Create SQLite FTS5 virtual table for fast keyword search when supported."""
    global FTS_AVAILABLE
    if not IS_SQLITE:
        FTS_AVAILABLE = False
        return
    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "CREATE VIRTUAL TABLE IF NOT EXISTS documents_fts USING fts5("
                    "doc_id UNINDEXED, filename, extracted_text, data_json, "
                    "tokenize='unicode61')"
                )
            )
        FTS_AVAILABLE = True
    except Exception:
        FTS_AVAILABLE = False


def init_db():
    Base.metadata.create_all(engine)
    _migrate_sqlite_columns()
    _init_fts5()


init_db()


def sync_fts(db, doc: Document):
    """Keep the FTS5 index in sync with a document row."""
    if not FTS_AVAILABLE:
        return
    try:
        db.execute(
            text("DELETE FROM documents_fts WHERE doc_id = :id"),
            {"id": doc.id},
        )
        db.execute(
            text(
                "INSERT INTO documents_fts (doc_id, filename, extracted_text, data_json) "
                "VALUES (:id, :fn, :txt, :dj)"
            ),
            {
                "id": doc.id,
                "fn": doc.filename or "",
                "txt": (doc.extracted_text or "")[:100000],
                "dj": doc.data_json or "{}",
            },
        )
    except Exception:
        pass


def delete_fts(db, doc_id: str):
    if not FTS_AVAILABLE:
        return
    try:
        db.execute(text("DELETE FROM documents_fts WHERE doc_id = :id"), {"id": doc_id})
    except Exception:
        pass


def search_fts_ids(db, query: str) -> list[str] | None:
    """Return matching document IDs from FTS5, or None if FTS5 is unavailable/fails."""
    if not FTS_AVAILABLE or not query.strip():
        return None
    tokens = [t.replace('"', "").strip() for t in query.strip().split() if t.strip()]
    if not tokens:
        return None
    fts_query = " AND ".join(f'"{t}"*' for t in tokens[:10])
    try:
        rows = db.execute(
            text("SELECT doc_id FROM documents_fts WHERE documents_fts MATCH :q LIMIT 200"),
            {"q": fts_query},
        ).fetchall()
        return [r[0] for r in rows]
    except Exception:
        return None


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def event(db, doc_id: str, action: str, detail: str = ""):
    db.add(
        History(
            document_id=doc_id,
            timestamp=now(),
            event=action,
            detail=detail,
        )
    )
