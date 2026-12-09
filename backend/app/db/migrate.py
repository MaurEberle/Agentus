"""Schema v1 per store. Callers never CREATE TABLE outside this module."""

from __future__ import annotations

import json
import logging
import sqlite3

from app.common.types import StoreId

_SETTINGS_V1 = (
    """
    CREATE TABLE app_settings (
      id INTEGER PRIMARY KEY CHECK (id = 1),
      payload TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE credentials (
      id TEXT PRIMARY KEY,
      name TEXT NOT NULL,
      kind TEXT NOT NULL,
      mask TEXT NOT NULL,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE mcp_servers (
      id TEXT PRIMARY KEY,
      payload TEXT NOT NULL
    )
    """,
)

_HELP_V1 = (
    """
    CREATE TABLE help_messages (
      id TEXT PRIMARY KEY,
      role TEXT NOT NULL,
      content TEXT NOT NULL,
      created_at TEXT NOT NULL,
      sources TEXT
    )
    """,
    """
    CREATE TABLE help_chat_rag_chunks (
      id TEXT PRIMARY KEY,
      source TEXT,
      section TEXT,
      text TEXT NOT NULL,
      file_hash TEXT,
      embedding BLOB,
      embedding_model_id TEXT,
      dimension INTEGER
    )
    """,
)

_WORKSPACE_V1 = (
    """
    CREATE TABLE networks (
      id TEXT PRIMARY KEY,
      name TEXT NOT NULL,
      description TEXT,
      tags TEXT NOT NULL DEFAULT '[]',
      document TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      last_used_at TEXT,
      last_run_id TEXT
    )
    """,
    """
    CREATE TABLE network_rag_collections (
      network_id TEXT NOT NULL,
      node_id TEXT NOT NULL,
      source_path TEXT,
      embedding_model_id TEXT,
      dimension INTEGER,
      state TEXT NOT NULL DEFAULT 'missing',
      updated_at TEXT,
      PRIMARY KEY (network_id, node_id),
      FOREIGN KEY (network_id) REFERENCES networks(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE network_rag_chunks (
      id TEXT PRIMARY KEY,
      network_id TEXT NOT NULL,
      node_id TEXT NOT NULL,
      source TEXT,
      section TEXT,
      text TEXT NOT NULL,
      file_hash TEXT,
      embedding BLOB,
      embedding_model_id TEXT,
      dimension INTEGER,
      FOREIGN KEY (network_id, node_id)
        REFERENCES network_rag_collections(network_id, node_id) ON DELETE CASCADE
    )
    """,
    "CREATE INDEX idx_nrc_net_node ON network_rag_chunks(network_id, node_id)",
)

_HISTORY_V1 = (
    """
    CREATE TABLE runs (
      id TEXT PRIMARY KEY,
      network_id TEXT NOT NULL,
      network_name TEXT NOT NULL,
      started_at TEXT NOT NULL,
      ended_at TEXT,
      outcome TEXT NOT NULL,
      error_message TEXT,
      error_class TEXT,
      error_node_id TEXT,
      error_node_name TEXT,
      graph_snapshot TEXT,
      chat TEXT,
      models TEXT NOT NULL DEFAULT '[]'
    )
    """,
    """
    CREATE TABLE llm_calls (
      id TEXT PRIMARY KEY,
      run_id TEXT NOT NULL,
      node_id TEXT,
      node_name TEXT,
      provider TEXT NOT NULL,
      model TEXT NOT NULL,
      ok INTEGER NOT NULL,
      duration_ms INTEGER,
      tokens_in INTEGER,
      tokens_out INTEGER,
      error_message TEXT,
      FOREIGN KEY (run_id) REFERENCES runs(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE run_logs (
      id TEXT PRIMARY KEY,
      run_id TEXT NOT NULL,
      ts TEXT NOT NULL,
      level TEXT NOT NULL,
      node_id TEXT,
      node_name TEXT,
      message TEXT NOT NULL,
      payload TEXT,
      stack TEXT,
      FOREIGN KEY (run_id) REFERENCES runs(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE run_steps (
      run_id TEXT NOT NULL,
      node_id TEXT NOT NULL,
      node_name TEXT,
      role TEXT,
      type TEXT,
      status TEXT,
      wait_reason TEXT,
      error_message TEXT,
      PRIMARY KEY (run_id, node_id),
      FOREIGN KEY (run_id) REFERENCES runs(id) ON DELETE CASCADE
    )
    """,
    "CREATE INDEX idx_runs_started ON runs(started_at)",
    "CREATE INDEX idx_logs_run ON run_logs(run_id, ts)",
    "CREATE INDEX idx_calls_run ON llm_calls(run_id)",
)

V1: dict[StoreId, tuple[str, ...]] = {
    "settings": _SETTINGS_V1,
    "help": _HELP_V1,
    "workspace": _WORKSPACE_V1,
    "history": _HISTORY_V1,
}


log = logging.getLogger("agentus.db")

# Columns that later versions added. A store whose version number says "done" but
# that lacks one gets it here: another code state had used version 3 of the history
# store for a column "briefing", so runs.memory never came and no run course was
# ever stored (Dev Team history, 2026-11-17).
_REQUIRED_COLUMNS: dict[str, tuple[tuple[str, str, str], ...]] = {
    "help": (
        ("help_chat_rag_chunks", "locale", "TEXT"),
        ("help_chat_rag_chunks", "embedding_provider", "TEXT"),
    ),
    "history": (
        ("runs", "updated_at", "TEXT"),
        ("runs", "memory", "TEXT"),
    ),
    "workspace": (
        ("network_rag_collections", "content_fingerprint", "TEXT"),
        ("prompts", "created_at", "TEXT"),
        ("model_downloads", "digests", "TEXT NOT NULL DEFAULT '[]'"),
        ("model_downloads", "preinstalled", "INTEGER NOT NULL DEFAULT 0"),
        ("model_downloads", "companion", "TEXT"),
        ("networks", "version", "INTEGER NOT NULL DEFAULT 1"),
        ("networks", "revision", "INTEGER NOT NULL DEFAULT 1"),
    ),
}


def ensure_columns(store: StoreId, conn: sqlite3.Connection) -> list[str]:
    """Add every required column that is missing. Returns ``table.column`` of those added."""
    added: list[str] = []
    for table, column, ddl in _REQUIRED_COLUMNS.get(store, ()):
        rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
        if not rows:
            continue
        names = {str(row[1]) for row in rows}
        if column in names:
            continue
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
        added.append(f"{table}.{column}")
        log.warning("store %s: added missing column %s.%s", store, table, column)
    return added


_WORKSPACE_V9 = (
    """
    CREATE TABLE IF NOT EXISTS architect_sessions (
      id TEXT PRIMARY KEY,
      title TEXT NOT NULL DEFAULT '',
      provider TEXT NOT NULL,
      model TEXT NOT NULL,
      credential_id TEXT,
      catalog_hash TEXT NOT NULL DEFAULT '',
      state TEXT NOT NULL DEFAULT 'ended',
      brief TEXT,
      draft TEXT,
      ids TEXT,
      source TEXT,
      applied TEXT,
      proposal TEXT,
      counters TEXT,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      last_input_at TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS architect_messages (
      id TEXT PRIMARY KEY,
      session_id TEXT NOT NULL,
      role TEXT NOT NULL,
      content TEXT NOT NULL,
      tools TEXT,
      created_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS architect_messages_session ON architect_messages (session_id, created_at)",
)


_WORKSPACE_V10 = """
    CREATE TABLE IF NOT EXISTS network_versions (
      network_id TEXT NOT NULL,
      version INTEGER NOT NULL,
      document TEXT NOT NULL,
      content_hash TEXT NOT NULL,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      source TEXT NOT NULL,
      note TEXT,
      pinned INTEGER NOT NULL DEFAULT 0,
      restored_from INTEGER,
      PRIMARY KEY (network_id, version)
    )
"""


# The architect's example index, separate from the help chat's (E-8).
_WORKSPACE_V11 = """
    CREATE TABLE IF NOT EXISTS architect_examples (
      id TEXT PRIMARY KEY,
      source TEXT NOT NULL,
      network_id TEXT,
      content_hash TEXT NOT NULL,
      title TEXT NOT NULL,
      description TEXT NOT NULL,
      draft TEXT NOT NULL,
      flags TEXT NOT NULL,
      catalog_hash TEXT,
      embedding TEXT,
      embedding_model TEXT,
      updated_at TEXT NOT NULL
    )
"""


def migrate(store: StoreId, conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY)"
    )
    row = conn.execute("SELECT MAX(version) AS v FROM schema_migrations").fetchone()
    current = int(row["v"]) if row is not None and row["v"] is not None else 0
    if current < 1:
        conn.execute("BEGIN")
        try:
            for statement in V1[store]:
                conn.execute(statement)
            conn.execute("INSERT INTO schema_migrations (version) VALUES (1)")
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        current = 1
    if store == "help" and current < 2:
        conn.execute("BEGIN")
        try:
            conn.execute("ALTER TABLE help_chat_rag_chunks ADD COLUMN locale TEXT")
            conn.execute("INSERT INTO schema_migrations (version) VALUES (2)")
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        current = 2
    if store == "help" and current < 3:
        conn.execute("BEGIN")
        try:
            conn.execute(
                "ALTER TABLE help_chat_rag_chunks ADD COLUMN embedding_provider TEXT"
            )
            conn.execute("INSERT INTO schema_migrations (version) VALUES (3)")
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    if store == "history" and current < 2:
        conn.execute("BEGIN")
        try:
            conn.execute("ALTER TABLE runs ADD COLUMN updated_at TEXT")
            conn.execute("INSERT INTO schema_migrations (version) VALUES (2)")
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        current = 2
    if store == "history" and current < 3:
        conn.execute("BEGIN")
        try:
            conn.execute("ALTER TABLE runs ADD COLUMN memory TEXT")
            conn.execute("INSERT INTO schema_migrations (version) VALUES (3)")
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    if store == "workspace" and current < 2:
        conn.execute("BEGIN")
        try:
            conn.execute(
                "ALTER TABLE network_rag_collections ADD COLUMN content_fingerprint TEXT"
            )
            conn.execute("INSERT INTO schema_migrations (version) VALUES (2)")
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        current = 2
    if store == "workspace" and current < 3:
        conn.execute("BEGIN")
        try:
            conn.execute(
                """
                CREATE TABLE prompts (
                  id TEXT PRIMARY KEY,
                  name TEXT NOT NULL,
                  description TEXT,
                  tags TEXT NOT NULL DEFAULT '[]',
                  body TEXT NOT NULL DEFAULT '',
                  created_at TEXT,
                  updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute("INSERT INTO schema_migrations (version) VALUES (3)")
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        current = 3
    if store == "workspace" and current < 4:
        conn.execute("BEGIN")
        try:
            columns = {row[1] for row in conn.execute("PRAGMA table_info(prompts)").fetchall()}
            if "created_at" not in columns:
                conn.execute("ALTER TABLE prompts ADD COLUMN created_at TEXT")
            conn.execute("UPDATE prompts SET created_at = updated_at WHERE created_at IS NULL")
            conn.execute("INSERT INTO schema_migrations (version) VALUES (4)")
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        current = 4
    if store == "workspace" and current < 5:
        conn.execute("BEGIN")
        try:
            conn.execute(
                """
                CREATE TABLE model_tags (
                  model_key TEXT PRIMARY KEY,
                  tags TEXT NOT NULL DEFAULT '[]'
                )
                """
            )
            conn.execute("INSERT INTO schema_migrations (version) VALUES (5)")
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        current = 5
    if store == "workspace" and current < 6:
        conn.execute("BEGIN")
        try:
            conn.execute(
                """
                CREATE TABLE model_downloads (
                  id TEXT PRIMARY KEY,
                  model TEXT NOT NULL,
                  label TEXT NOT NULL,
                  publisher TEXT,
                  size_bytes INTEGER,
                  status TEXT NOT NULL,
                  position INTEGER NOT NULL,
                  error_key TEXT,
                  created_at TEXT NOT NULL,
                  updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE download_gate (
                  id INTEGER PRIMARY KEY CHECK (id = 1),
                  paused INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            conn.execute("INSERT INTO download_gate (id, paused) VALUES (1, 0)")
            conn.execute("INSERT INTO schema_migrations (version) VALUES (6)")
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        current = 6
    if store == "workspace" and current < 7:
        conn.execute("BEGIN")
        try:
            conn.execute("ALTER TABLE model_downloads ADD COLUMN digests TEXT NOT NULL DEFAULT '[]'")
            conn.execute("INSERT INTO schema_migrations (version) VALUES (7)")
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        current = 7
    if store == "workspace" and current < 8:
        # M19: a download of a model that was installed before must never delete it.
        conn.execute("BEGIN")
        try:
            conn.execute(
                "ALTER TABLE model_downloads ADD COLUMN preinstalled INTEGER NOT NULL DEFAULT 0"
            )
            conn.execute("INSERT INTO schema_migrations (version) VALUES (8)")
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        current = 8
    if store == "workspace" and current < 9:
        # Architect sessions and their chat (fix/netz-architekt/entwurf.md, 10).
        conn.execute("BEGIN")
        try:
            for statement in _WORKSPACE_V9:
                conn.execute(statement)
            conn.execute("INSERT INTO schema_migrations (version) VALUES (9)")
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        current = 9
    if store == "workspace" and current < 10:
        # Network versions (fix/netz-versionen/entwurf.md, 13).
        conn.execute("BEGIN")
        try:
            columns = {str(row[1]) for row in conn.execute("PRAGMA table_info(networks)").fetchall()}
            for column in ("version", "revision"):
                if column not in columns:
                    conn.execute(f"ALTER TABLE networks ADD COLUMN {column} INTEGER NOT NULL DEFAULT 1")
            conn.execute(_WORKSPACE_V10)
            from app.db.networks import content_hash

            for row in conn.execute("SELECT id, document, updated_at FROM networks").fetchall():
                try:
                    document = json.loads(row["document"] or "{}")
                except ValueError:
                    document = {}
                conn.execute(
                    """
                    INSERT OR IGNORE INTO network_versions (
                      network_id, version, document, content_hash, created_at, updated_at, source, note, pinned, restored_from
                    ) VALUES (?, 1, ?, ?, ?, ?, 'migration', NULL, 0, NULL)
                    """,
                    (row["id"], row["document"], content_hash(document if isinstance(document, dict) else {}),
                     row["updated_at"], row["updated_at"]),
                )
            conn.execute("UPDATE networks SET version = 1, revision = 1")
            conn.execute("INSERT INTO schema_migrations (version) VALUES (10)")
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        current = 10
    if store == "workspace" and current < 11:
        conn.execute("BEGIN")
        try:
            conn.execute(_WORKSPACE_V11)
            conn.execute("INSERT INTO schema_migrations (version) VALUES (11)")
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        current = 11
    if store == "workspace" and current < 12:
        # A second file to download and join after the pull (Qwen4 n-gram table, 2026-12-08).
        conn.execute("BEGIN")
        try:
            columns = {str(row[1]) for row in conn.execute("PRAGMA table_info(model_downloads)").fetchall()}
            if "companion" not in columns:
                conn.execute("ALTER TABLE model_downloads ADD COLUMN companion TEXT")
            conn.execute("INSERT INTO schema_migrations (version) VALUES (12)")
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        current = 12
    ensure_columns(store, conn)
