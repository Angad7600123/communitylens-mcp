"""Versioned SQLite storage. Cleanup is a local maintenance action, never an MCP tool."""

import argparse
import os
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path

from communitylens.adapters.fixtures import sample, synthetic
from communitylens.models import Snapshot

VERSION = 1
RECOVERY = "Snapshot store unreadable or incompatible. Preserve the database and set COMMUNITYLENS_HOME to a fresh directory."


def local_store():
    root = Path(os.environ.get("COMMUNITYLENS_HOME") or Path.home() / ".communitylens")
    try:
        days = int(os.getenv("COMMUNITYLENS_RETENTION_DAYS", "30"))
    except ValueError:
        raise ValueError("Retention must be an integer number of days.") from None
    return SnapshotStore(root / "snapshots.sqlite3", days)


class SnapshotStore:
    def __init__(self, path: Path, days: int = 30):
        if not 0 <= days <= 3650:
            raise ValueError("Retention must be 0 (indefinite) or 1–3650 days.")
        self.path = path
        self.days = days

    @contextmanager
    def connect(self, write=False):
        try:
            if write:
                self.path.parent.mkdir(parents=True, exist_ok=True)
            uri = self.path.resolve().as_uri() + ("?mode=rwc" if write else "?mode=ro")
            with closing(sqlite3.connect(uri, uri=True, timeout=2)) as db, db:
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                version = db.execute("PRAGMA user_version").fetchone()[0]
                columns = [row[1] for row in db.execute("PRAGMA table_info(snapshots)")]
                if version == 0:
                    if not columns:
                        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table'").fetchone():
                            raise ValueError(RECOVERY)
                        if write:
                            db.execute(
                                "CREATE TABLE snapshots (id TEXT PRIMARY KEY, payload TEXT NOT NULL)"
                            )
                    elif columns != ["id", "payload"]:
                        raise ValueError(RECOVERY)
                    if write:
                        db.execute("ALTER TABLE snapshots ADD COLUMN expires_at INTEGER")
                        db.execute("CREATE INDEX snapshot_expiry ON snapshots(expires_at)")
                        db.execute(f"PRAGMA user_version={VERSION}")
                        version = VERSION
                elif version != VERSION or columns != ["id", "payload", "expires_at"]:
                    raise ValueError(RECOVERY)
                yield db, version
        except sqlite3.IntegrityError:
            raise
        except (OSError, sqlite3.DatabaseError) as exc:
            raise ValueError(RECOVERY) from exc

    def save(self, snapshot: Snapshot) -> None:
        if snapshot.source != "github" or not snapshot.snapshot_id.startswith("gh-"):
            raise ValueError("Only GitHub captures may be persisted.")
        expiry = int(time.time()) + self.days * 86400 if self.days else None
        with self.connect(write=True) as (db, _):
            db.execute(
                "INSERT INTO snapshots(id,payload,expires_at) VALUES (?,?,?)",
                (snapshot.snapshot_id, snapshot.model_dump_json(), expiry),
            )

    def read(self, snapshot_id: str) -> Snapshot:
        if snapshot_id == "cli-may-2026-v1":
            return sample()
        if snapshot_id == "synthetic-v1":
            return synthetic()
        if self.path.is_file():
            with self.connect() as (db, version):
                if not version and not db.execute("PRAGMA table_info(snapshots)").fetchone():
                    raise ValueError("Snapshot store is empty.")
                expiry = "expires_at" if version else "NULL"
                row = db.execute(
                    f"SELECT payload,{expiry} FROM snapshots WHERE id=?", (snapshot_id,)
                ).fetchone()
            if row:
                if row[1] is not None and row[1] <= time.time():
                    raise ValueError("Snapshot has expired. Run a new capture.")
                try:
                    snapshot = Snapshot.model_validate_json(row[0])
                    if snapshot.snapshot_id != snapshot_id or snapshot.source != "github":
                        raise ValueError
                    return snapshot
                except ValueError:
                    raise ValueError(RECOVERY) from None
        raise ValueError("Unknown snapshot ID. Run compare_issue_periods to obtain a valid ID.")

    def cleanup(self, apply=False) -> int:
        if not self.path.is_file():
            return 0
        with self.connect(write=apply) as (db, version):
            if not version:
                return 0
            now = (int(time.time()),)
            where = " WHERE expires_at IS NOT NULL AND expires_at<=?"
            count = db.execute("SELECT COUNT(*) FROM snapshots" + where, now).fetchone()[0]
            if apply and count:
                db.execute("DELETE FROM snapshots" + where, now)
            return count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Preview local expiry cleanup. Only --apply removes expired rows."
    )
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    store = local_store()
    print(store.path)
    print(
        "Deleted" if args.apply else "Would delete", store.cleanup(args.apply), "expired snapshots."
    )
