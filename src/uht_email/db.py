"""Atomic SQLite (WAL) database for 1:1 iCloud+ Hide My Email pool management."""
from __future__ import annotations

import csv
import json
import os
import re
import sqlite3
from pathlib import Path
from typing import Any

from .phone_client import load_dotenv

CLEAN_UNICODE_RE = re.compile(r"[\u200b-\u200f\u2060\ufeff]")
HYPHEN_RE = re.compile(r"[\u2010-\u2015\u2212]")
EMAIL_RE = re.compile(r"([A-Za-z0-9._+-]+@icloud\.com)", re.I)


def default_db_path() -> Path:
    env = load_dotenv()
    raw = os.environ.get("UHT_DB_PATH") or env.get("UHT_DB_PATH") or "./data/icloud_recovery_emails.db"
    return Path(raw).expanduser()


def default_json_path() -> Path:
    env = load_dotenv()
    raw = os.environ.get("UHT_JSON_PATH") or env.get("UHT_JSON_PATH") or "./data/icloud_recovery_emails.json"
    return Path(raw).expanduser()


def default_primary_apple_id() -> str:
    env = load_dotenv()
    return (os.environ.get("PRIMARY_APPLE_ID") or env.get("PRIMARY_APPLE_ID") or "").strip().lower()


def normalize_text(raw: str) -> str:
    """Strip Apple invisible word-joiners (U+2060) and normalize non-breaking hyphens (U+2011)."""
    return HYPHEN_RE.sub("-", CLEAN_UNICODE_RE.sub("", raw or "")).strip()


def extract_icloud_email(raw: str, *, exclude_primary: str = "") -> str | None:
    """Extract a clean lowercase @icloud.com Hide My Email alias, excluding the primary Apple ID."""
    cleaned = normalize_text(raw)
    m = EMAIL_RE.search(cleaned)
    if not m:
        return None
    em = m.group(1).lower()
    if exclude_primary and em == exclude_primary.lower():
        return None
    return em


class AliasPoolDB:
    """Thread/process-safe SQLite WAL pool guaranteeing strict 1:1 alias assignment."""

    def __init__(self, db_path: Path | None = None, json_mirror: Path | None = None) -> None:
        self.db_path = db_path or default_db_path()
        self.json_mirror = json_mirror if json_mirror is not None else default_json_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.db_path, timeout=30.0)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA busy_timeout=30000")
        self._init_schema()

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "AliasPoolDB":
        return self

    def __exit__(self, *_args: Any) -> None:
        self.close()

    def _init_schema(self) -> None:
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS icloud_recovery_emails (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL UNIQUE,
                label TEXT NOT NULL DEFAULT '',
                source TEXT NOT NULL DEFAULT 'iphone_hide_my_email',
                apple_id TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'available',
                assigned_target TEXT,
                assigned_slot TEXT,
                notes TEXT,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            )
            """
        )
        self.conn.commit()

    def upsert_alias(
        self,
        email: str,
        label: str,
        *,
        source: str,
        apple_id: str = "",
        status: str = "available",
        notes: str = "",
        exclude_primary: str = "",
    ) -> bool:
        em = extract_icloud_email(email, exclude_primary=exclude_primary)
        if not em:
            return False
        cur = self.conn.execute("SELECT 1 FROM icloud_recovery_emails WHERE lower(email) = ?", (em,))
        existed = cur.fetchone() is not None
        self.conn.execute(
            """
            INSERT INTO icloud_recovery_emails (email, label, source, apple_id, status, notes)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(email) DO UPDATE SET
                label = CASE WHEN excluded.label != '' THEN excluded.label ELSE label END,
                updated_at = datetime('now')
            """,
            (em, label.strip(), source, apple_id.strip().lower(), status, notes),
        )
        self.conn.commit()
        self.export_json()
        return not existed

    def next_label_index(self, *, start_at: int = 1) -> int:
        rows = self.conn.execute("SELECT label FROM icloud_recovery_emails").fetchall()
        max_num = start_at - 1
        for (lbl,) in rows:
            m = re.search(r"(\d+)", str(lbl or ""))
            if m:
                val = int(m.group(1))
                if val < 100000:
                    max_num = max(max_num, val)
        return max_num + 1

    def claim(
        self,
        *,
        slot: str,
        target_email: str,
        virgin_only: bool = False,
        notes: str = "",
    ) -> dict[str, Any] | None:
        """Atomically claim 1 unique available alias for (slot, target_email). Idempotent per target."""
        cur = self.conn.execute(
            """
            SELECT id, email, label, status, assigned_slot, assigned_target
              FROM icloud_recovery_emails
             WHERE lower(assigned_target) = ? OR (assigned_slot = ? AND ? != '')
             LIMIT 1
            """,
            (target_email.lower(), slot, slot),
        )
        existing = cur.fetchone()
        if existing:
            return {
                "id": existing[0],
                "email": existing[1],
                "label": existing[2],
                "status": existing[3],
                "assigned_slot": existing[4],
                "assigned_target": existing[5],
                "reused_existing_assignment": True,
            }

        extra_where = "AND source != 'iphone_hide_my_email_existing'" if virgin_only else ""
        cur = self.conn.execute(
            f"""
            SELECT id, email, label
              FROM icloud_recovery_emails
             WHERE status = 'available' {extra_where}
             ORDER BY id ASC
             LIMIT 1
            """
        )
        avail = cur.fetchone()
        if not avail:
            return None
        rid, alias, lbl = int(avail[0]), str(avail[1]), str(avail[2])
        note_suffix = notes or f"Assigned to {slot} ({target_email})"
        self.conn.execute(
            """
            UPDATE icloud_recovery_emails
               SET status = 'assigned',
                   assigned_target = ?,
                   assigned_slot = ?,
                   notes = CASE WHEN COALESCE(notes, '') = '' THEN ? ELSE notes || ' | ' || ? END,
                   updated_at = datetime('now')
             WHERE id = ?
            """,
            (target_email, slot, note_suffix, note_suffix, rid),
        )
        self.conn.commit()
        self.export_json()
        return {
            "id": rid,
            "email": alias,
            "label": lbl,
            "status": "assigned",
            "assigned_slot": slot,
            "assigned_target": target_email,
            "reused_existing_assignment": False,
        }

    def reserve(self, *, slot: str, target_email: str) -> str | None:
        """Temporarily reserve an unused alias (call `commit` if used, or `release` if unused)."""
        cur = self.conn.execute(
            "SELECT email FROM icloud_recovery_emails WHERE lower(assigned_target) = ? OR assigned_slot = ? LIMIT 1",
            (target_email.lower(), slot),
        )
        row = cur.fetchone()
        if row:
            return str(row[0])
        cur = self.conn.execute(
            "SELECT id, email FROM icloud_recovery_emails WHERE status = 'available' ORDER BY id ASC LIMIT 1"
        )
        avail = cur.fetchone()
        if not avail:
            return None
        rid, alias = int(avail[0]), str(avail[1])
        self.conn.execute(
            """
            UPDATE icloud_recovery_emails
               SET status = 'reserved', assigned_target = ?, assigned_slot = ?, updated_at = datetime('now')
             WHERE id = ?
            """,
            (target_email, slot, rid),
        )
        self.conn.commit()
        self.export_json()
        return alias

    def release(self, email: str) -> bool:
        """Release a reserved (or assigned) alias back to `available`."""
        cur = self.conn.execute(
            """
            UPDATE icloud_recovery_emails
               SET status = 'available', assigned_target = NULL, assigned_slot = NULL, updated_at = datetime('now')
             WHERE lower(email) = ?
            """,
            (email.strip().lower(),),
        )
        self.conn.commit()
        self.export_json()
        return cur.rowcount > 0

    def stats(self) -> dict[str, int]:
        rows = self.conn.execute(
            "SELECT status, count(*) FROM icloud_recovery_emails GROUP BY status ORDER BY status"
        ).fetchall()
        out = {str(r[0]): int(r[1]) for r in rows}
        out["total"] = sum(out.values())
        return out

    def list_rows(self, *, status: str | None = None) -> list[dict[str, Any]]:
        if status:
            rows = self.conn.execute(
                """
                SELECT id, email, label, source, apple_id, status, assigned_target, assigned_slot, notes, created_at, updated_at
                  FROM icloud_recovery_emails WHERE status = ? ORDER BY id
                """,
                (status,),
            ).fetchall()
        else:
            rows = self.conn.execute(
                """
                SELECT id, email, label, source, apple_id, status, assigned_target, assigned_slot, notes, created_at, updated_at
                  FROM icloud_recovery_emails ORDER BY id
                """
            ).fetchall()
        return [
            {
                "id": r[0],
                "email": r[1],
                "label": r[2],
                "source": r[3],
                "apple_id": r[4],
                "status": r[5],
                "assigned_target": r[6],
                "assigned_slot": r[7],
                "notes": r[8],
                "created_at": r[9],
                "updated_at": r[10],
            }
            for r in rows
        ]

    def export_json(self, path: Path | None = None) -> int:
        target = path or self.json_mirror
        if not target:
            return 0
        target.parent.mkdir(parents=True, exist_ok=True)
        rows = self.list_rows()
        target.write_text(json.dumps(rows, indent=2), encoding="utf-8")
        return len(rows)

    def export_csv(self, path: Path) -> int:
        rows = self.list_rows()
        path.parent.mkdir(parents=True, exist_ok=True)
        fieldnames = [
            "id", "email", "label", "source", "apple_id", "status",
            "assigned_slot", "assigned_target", "notes", "created_at", "updated_at",
        ]
        with open(path, "w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
        return len(rows)
