from __future__ import annotations

import logging
import re
from pathlib import Path

from app.db import get_conn

log = logging.getLogger("kazna.migrate")

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"


def _split_statements(sql: str) -> list[str]:
    # убираем комментарии -- и режем по ;
    lines: list[str] = []
    for line in sql.splitlines():
        stripped = line.strip()
        if stripped.startswith("--"):
            continue
        lines.append(line)
    text = "\n".join(lines)
    parts = re.split(r";\s*\n", text)
    out: list[str] = []
    for p in parts:
        s = p.strip().rstrip(";").strip()
        if s:
            out.append(s)
    return out


def apply_migrations() -> None:
    files = sorted(SQL_DIR.glob("*.sql"))
    if not files:
        return
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
              filename TEXT PRIMARY KEY,
              applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
            """
        )
        done = {
            r["filename"]
            for r in conn.execute("SELECT filename FROM schema_migrations").fetchall()
        }
        for path in files:
            name = path.name
            if name in done:
                continue
            if name == "001_init.sql":
                exists = conn.execute(
                    """
                    SELECT 1 FROM information_schema.tables
                    WHERE table_name = 'payment_requests'
                    """
                ).fetchone()
                if exists:
                    conn.execute(
                        "INSERT INTO schema_migrations (filename) VALUES (%s) ON CONFLICT DO NOTHING",
                        (name,),
                    )
                    continue
            sql = path.read_text(encoding="utf-8")
            log.info("applying migration %s", name)
            for stmt in _split_statements(sql):
                conn.execute(stmt)
            conn.execute(
                "INSERT INTO schema_migrations (filename) VALUES (%s) ON CONFLICT DO NOTHING",
                (name,),
            )
            log.info("migration %s done", name)
