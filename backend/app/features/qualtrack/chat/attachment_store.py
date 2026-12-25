"""Session-owned document storage. This module only opens attachment databases."""

import hashlib
import json
import re
import shutil
import sqlite3
from contextlib import closing
from threading import RLock
from uuid import UUID, uuid4

from app.core.paths import DATA_DIR
from app.features.qualtrack.chat.attachment_extract import numeric

DATA = DATA_DIR
MAX_ATTACHMENTS = 8
storage_lock = RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY, session TEXT NOT NULL, filename TEXT NOT NULL, sha256 TEXT NOT NULL,
    original TEXT NOT NULL, metadata TEXT NOT NULL, warnings TEXT NOT NULL,
    UNIQUE(session, sha256)
);
CREATE TABLE IF NOT EXISTS document_elements (
    id INTEGER PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents ON DELETE CASCADE,
    kind TEXT NOT NULL, source TEXT NOT NULL, text TEXT NOT NULL, metadata TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS document_assets (
    id INTEGER PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents ON DELETE CASCADE,
    source TEXT NOT NULL, original TEXT NOT NULL, preview TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS document_tables (
    name TEXT PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents ON DELETE CASCADE,
    source TEXT NOT NULL, header_row INTEGER NOT NULL, last_row INTEGER NOT NULL, columns TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS document_chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT, document_id TEXT NOT NULL REFERENCES documents ON DELETE CASCADE,
    source TEXT NOT NULL, text TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS elements_document ON document_elements(document_id);
CREATE INDEX IF NOT EXISTS assets_document ON document_assets(document_id);
CREATE INDEX IF NOT EXISTS tables_document ON document_tables(document_id);
CREATE INDEX IF NOT EXISTS chunks_document ON document_chunks(document_id);
CREATE TABLE IF NOT EXISTS vectors.embeddings (
    chunk_id INTEGER PRIMARY KEY, model TEXT NOT NULL, embedding BLOB NOT NULL
);
"""


def dumps(value):
    return json.dumps(value, ensure_ascii=False, default=str)


def database(*, readonly=False, vectors=False, initialize=False):
    filename = DATA / "attachments.db"
    if initialize:
        DATA.mkdir(parents=True, exist_ok=True)
    mode = "ro" if readonly else "rwc" if initialize else "rw"
    db = sqlite3.connect(filename.as_uri() + f"?mode={mode}", uri=True, timeout=15)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        if vectors:
            db.execute("ATTACH DATABASE ? AS vectors", ((DATA / "attachment_vectors.db").as_uri() + f"?mode={mode}",))
        if initialize:
            db.executescript(SCHEMA)
        if readonly:
            db.execute("PRAGMA query_only = ON")
        else:
            db.execute("PRAGMA main.secure_delete = ON")
            if vectors:
                db.execute("PRAGMA vectors.secure_delete = ON")
        return db
    except Exception:
        db.close()
        raise


def asset_directory(document_id):
    return DATA / "attachments" / UUID(document_id).hex


def delete_directory(directory):
    root = (DATA / "attachments").resolve()
    if directory.is_symlink() or directory.resolve().parent != root:
        raise ValueError("Invalid attachment directory.")
    if directory.is_dir():
        shutil.rmtree(directory)


def description(row):
    return {"id": row["id"], "filename": row["filename"], "status": "ready",
            "warnings": json.loads(row["warnings"])}


def find_duplicate(db, session, digest):
    return db.execute("SELECT * FROM documents WHERE session = ? AND sha256 = ?", (session, digest)).fetchone()


def duplicate(session, data, extension):
    if not (DATA / "attachments.db").is_file():
        return None
    with closing(database(readonly=True)) as db:
        row = find_duplicate(db, session, hashlib.sha256(data).hexdigest())
        return description(row) if row and row["original"] == f"original{extension}" else None


def display_value(value):
    return "" if value is None else str(value)


def chunks(elements):
    """Group nearby prose by section, and keep spreadsheet row references useful."""
    current = []
    section = ""
    previous_location = None

    def flush():
        if current:
            location = current[0][0]
            if current[-1][0] != location:
                location += f" through {current[-1][0]}"
            yield location, (section + "\n" if section else "") + "\n".join(text for _, text in current)
            current.clear()

    for kind, source, text, metadata in elements:
        location = re.sub(r"(?:, |(?<=Document) |(?<=Presentation) )element \d+$", "", source)
        if kind in {"Title", "Header", "TableRows"} or location != previous_location:
            yield from flush()
            if location != previous_location:
                section = ""
        previous_location = location
        if kind in {"Title", "Header"}:
            section = text[:180]
        if kind == "TableRows":
            rows = metadata["rows"]
            header = " | ".join(map(display_value, rows[0][1]))[:300] if rows else ""
            for offset in range(0, len(rows), 6):
                group = rows[offset:offset + 6]
                content = "\n".join(f"Row {number}: " + " | ".join(map(display_value, values))
                                    for number, values in group)
                ref = f"{source}, row {group[0][0]}" if len(group) == 1 else (
                    f"{source}, rows {group[0][0]}–{group[-1][0]}")
                for start in range(0, len(content), 800):
                    yield ref, header + "\n" + content[start:start + 900]
            continue
        if kind == "Table" and source == "CSV":
            continue
        text = text.strip()
        for offset in range(0, len(text), 800):
            excerpt = text[offset:offset + 900]
            if sum(len(part) + 1 for _, part in current) + len(excerpt) > 1000:
                yield from flush()
            current.append((source, excerpt))
    yield from flush()


def write_table(db, document_id, number, entry):
    source, header_row, headers, rows = entry
    name = f"doc_{UUID(document_id).hex}_{number}"
    columns = []
    for index, title in enumerate(headers):
        raw = [values[index] for _, values in rows if values[index] is not None]
        converted = [numeric(value) for value in raw]
        kind = "TEXT"
        if raw and all(value is not None for value in converted):
            kind = "REAL" if any(isinstance(value, float) for value in converted) else "INTEGER"
        distinct = len({str(value).strip().casefold() for value in raw})
        columns.append({"name": f"c{index + 1}", "label": title, "type": kind,
                        "filled": len(raw), "distinct": distinct})
    definitions = ", ".join(f'{column["name"]} {column["type"]}' for column in columns)
    db.execute(f"CREATE TABLE {name} (source_row INTEGER PRIMARY KEY, {definitions})")
    marks = ", ".join("?" for _ in range(len(columns) + 1))
    db.executemany(f"INSERT INTO {name} VALUES ({marks})", (
        [row, *(None if value is None else str(value) if column["type"] == "TEXT" else numeric(value)
                for value, column in zip(values, columns))] for row, values in rows
    ))
    db.execute("INSERT INTO document_tables VALUES (?, ?, ?, ?, ?, ?)",
               (name, document_id, source, header_row, rows[-1][0], dumps(columns)))


def save(session, filename, extension, data, extracted):
    digest = hashlib.sha256(data).hexdigest()
    document_id = str(uuid4())
    directory = asset_directory(document_id)
    with storage_lock, closing(database(vectors=True, initialize=True)) as db:
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                existing = find_duplicate(db, session, digest)
                if existing:
                    return description(existing) | {"duplicate": True}
                if db.execute("SELECT COUNT(*) FROM documents WHERE session = ?", (session,)).fetchone()[0] >= MAX_ATTACHMENTS:
                    raise ValueError(f"Keep up to {MAX_ATTACHMENTS} attachments in a chat.")
                directory.mkdir(parents=True)
                original = f"original{extension}"
                (directory / original).write_bytes(data)
                warnings = sorted(extracted.warnings)
                db.execute("INSERT INTO documents VALUES (?, ?, ?, ?, ?, ?, ?)",
                           (document_id, session, filename, digest, original, dumps(extracted.metadata), dumps(warnings)))
                db.executemany("INSERT INTO document_elements(document_id, kind, source, text, metadata) VALUES (?, ?, ?, ?, ?)",
                               ((document_id, kind, source, text, dumps(meta))
                                for kind, source, text, meta in extracted.elements))
                for number, (source, image, preview) in enumerate(extracted.assets, 1):
                    raw_name, preview_name = f"asset-{number}.bin", f"asset-{number}.jpg"
                    (directory / raw_name).write_bytes(image)
                    if preview:
                        (directory / preview_name).write_bytes(preview)
                    else:
                        preview_name = str()
                    db.execute("INSERT INTO document_assets(document_id, source, original, preview) VALUES (?, ?, ?, ?)",
                               (document_id, source, raw_name, preview_name))
                db.executemany("INSERT INTO document_chunks(document_id, source, text) VALUES (?, ?, ?)",
                               ((document_id, source, text) for source, text in chunks(extracted.elements)))
                for number, table in enumerate(extracted.tables, 1):
                    try:
                        with_table_savepoint(db, document_id, number, table)
                    except (sqlite3.Error, ValueError, OverflowError):
                        warnings = sorted(set(warnings) | {"Some tables are available as extracted text only."})
                db.execute("UPDATE documents SET warnings = ? WHERE id = ?", (dumps(warnings), document_id))
            return {"id": document_id, "filename": filename, "status": "ready", "warnings": warnings}
        except Exception:
            delete_directory(directory)
            raise


def with_table_savepoint(db, document_id, number, table):
    db.execute("SAVEPOINT normalize")
    try:
        write_table(db, document_id, number, table)
    except Exception:
        db.execute("ROLLBACK TO normalize")
        raise
    finally:
        db.execute("RELEASE normalize")


def table_name(name):
    if not re.fullmatch(r"doc_[a-f0-9]{32}_[0-9]+", name):
        raise ValueError("Invalid attachment table.")
    return name


def remove(db, session, document_id):
    row = db.execute("SELECT id FROM documents WHERE session = ? AND id = ?", (session, document_id)).fetchone()
    if not row:
        return False
    for table, in db.execute("SELECT name FROM document_tables WHERE document_id = ?", (document_id,)):
        db.execute(f"DROP TABLE {table_name(table)}")
    db.execute("DELETE FROM vectors.embeddings WHERE chunk_id IN (SELECT id FROM document_chunks WHERE document_id = ?)",
               (document_id,))
    db.execute("DELETE FROM documents WHERE id = ?", (document_id,))
    return True


def delete(session, document_id):
    with storage_lock:
        if not (DATA / "attachments.db").is_file():
            return
        with closing(database(vectors=True)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            deleted = remove(db, session, document_id)
        if deleted:
            delete_directory(asset_directory(document_id))


def sweep(active_sessions):
    """Drop expired sessions and retry removal of directories left by interrupted writes."""
    with storage_lock:
        if not (DATA / "attachments.db").is_file():
            return
        with closing(database(vectors=True)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            active = active_sessions()
            for document_id, session in db.execute("SELECT id, session FROM documents").fetchall():
                if session not in active:
                    remove(db, session, document_id)
            retained = {UUID(row[0]).hex for row in db.execute("SELECT id FROM documents")}
        for directory in (DATA / "attachments").glob("*"):
            if directory.is_dir() and not directory.is_symlink() and re.fullmatch(r"[a-f0-9]{32}", directory.name):
                if directory.name not in retained:
                    delete_directory(directory)


def owned_documents(db, session, ids):
    marks = ", ".join("?" for _ in ids)
    return db.execute(f"SELECT * FROM documents WHERE session = ? AND id IN ({marks}) ORDER BY filename, id",
                      (session, *ids)).fetchall()


def records(db, table, ids):
    # The caller has already checked ownership. Names come from fixed call sites.
    marks = ", ".join("?" for _ in ids)
    return db.execute(f"SELECT * FROM {table} WHERE document_id IN ({marks})", ids).fetchall()


def image_preview(session, ids, asset_id):
    with storage_lock, closing(database(readonly=True)) as db:
        owned = {row["id"] for row in owned_documents(db, session, ids)}
        asset = db.execute("SELECT * FROM document_assets WHERE id = ?", (asset_id,)).fetchone()
        if asset and asset["preview"] and asset["document_id"] in owned:
            return (asset_directory(asset["document_id"]) / asset["preview"]).read_bytes()

