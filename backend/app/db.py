from __future__ import annotations
import sqlite3
from contextlib import contextmanager
from app.config import DB_PATH


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


@contextmanager
def db():
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _add_column(conn: sqlite3.Connection, table: str, ddl: str) -> None:
    name = ddl.split()[0]
    if name not in _columns(conn, table):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {ddl}")


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS projects (
          id INTEGER PRIMARY KEY,
          name TEXT NOT NULL,
          active TEXT NOT NULL DEFAULT '是'
        );
        CREATE TABLE IF NOT EXISTS modules (
          id INTEGER PRIMARY KEY,
          project_id INTEGER NOT NULL,
          name TEXT NOT NULL,
          path TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS changes (
          id INTEGER PRIMARY KEY,
          project_id INTEGER NOT NULL,
          path TEXT NOT NULL,
          digest TEXT NOT NULL,
          state TEXT NOT NULL DEFAULT '待编',
          at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS jobs (
          id INTEGER PRIMARY KEY,
          project_id INTEGER NOT NULL,
          change_id INTEGER,
          kind TEXT NOT NULL,
          state TEXT NOT NULL,
          cache_hit TEXT NOT NULL DEFAULT '否',
          at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS cache_entries (
          id INTEGER PRIMARY KEY,
          project_id INTEGER NOT NULL,
          key_digest TEXT NOT NULL,
          artifact_fp TEXT NOT NULL,
          size_kb INTEGER NOT NULL,
          hits INTEGER NOT NULL DEFAULT 0,
          state TEXT NOT NULL DEFAULT '有效',
          at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS artifacts (
          id INTEGER PRIMARY KEY,
          project_id INTEGER NOT NULL,
          job_id INTEGER,
          name TEXT NOT NULL,
          fingerprint TEXT NOT NULL,
          size_kb INTEGER NOT NULL,
          at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS policy (
          id INTEGER PRIMARY KEY CHECK (id = 1),
          max_entries INTEGER NOT NULL,
          ttl_min INTEGER NOT NULL,
          auto_invalidate TEXT NOT NULL DEFAULT '是',
          freeze TEXT NOT NULL DEFAULT '否'
        );
        CREATE TABLE IF NOT EXISTS inflight (
          id INTEGER PRIMARY KEY,
          project_id INTEGER NOT NULL,
          kind TEXT NOT NULL,
          target TEXT NOT NULL,
          state TEXT NOT NULL,
          policy_snap TEXT NOT NULL DEFAULT '',
          at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS events (
          id INTEGER PRIMARY KEY,
          project_id INTEGER NOT NULL,
          kind TEXT NOT NULL,
          detail TEXT NOT NULL DEFAULT '',
          at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS verify_proj (
          id INTEGER PRIMARY KEY,
          project_id INTEGER NOT NULL,
          kind TEXT NOT NULL,
          projection TEXT NOT NULL,
          at TEXT NOT NULL
        );
        -- 模块依赖边：downstream_module 依赖 upstream_module（工具层 -> 核心库）。
        -- 扇出作废沿此边反向遍历：谁依赖目标模块，谁的缓存键一并作废。
        CREATE TABLE IF NOT EXISTS module_deps (
          id INTEGER PRIMARY KEY,
          project_id INTEGER NOT NULL,
          upstream_module_id INTEGER NOT NULL,
          downstream_module_id INTEGER NOT NULL,
          UNIQUE (project_id, upstream_module_id, downstream_module_id)
        );
        -- 两阶段作废：起手只落"作废未确认"草稿，不动缓存格、不写台账；
        -- 确认后才真正落键，取消则整体退回，不允许留下半废状态。
        CREATE TABLE IF NOT EXISTS invalidate_drafts (
          id INTEGER PRIMARY KEY,
          project_id INTEGER NOT NULL,
          state TEXT NOT NULL DEFAULT '作废未确认',
          boundary TEXT NOT NULL,
          target_module_id INTEGER,
          target_key TEXT NOT NULL,
          target_path TEXT NOT NULL DEFAULT '',
          scope_json TEXT NOT NULL DEFAULT '[]',
          at TEXT NOT NULL,
          closed_at TEXT NOT NULL DEFAULT ''
        );
        """
    )
    # 旧库迁移（幂等）：补齐新增列。
    _add_column(conn, "cache_entries", "module_id INTEGER")
    _add_column(conn, "cache_entries", "invalidated_scope TEXT NOT NULL DEFAULT ''")
    _add_column(conn, "jobs", "target_key TEXT NOT NULL DEFAULT ''")
    _add_column(conn, "policy", "invalidate_boundary TEXT NOT NULL DEFAULT '本模'")
    # 回填旧缓存格归属的模块（按种子键的命名前缀）。
    conn.execute(
        """
        UPDATE cache_entries SET module_id = (
          SELECT m.id FROM modules m
          WHERE m.project_id = cache_entries.project_id
            AND (
              (cache_entries.key_digest LIKE 'dig-core%' AND m.path = 'src/core')
              OR (cache_entries.key_digest LIKE 'dig-util%' AND m.path = 'src/util')
              OR (cache_entries.key_digest LIKE 'dig-edge%' AND m.path = 'pkg/edge')
            )
        )
        WHERE module_id IS NULL
        """
    )
    conn.execute("UPDATE policy SET invalidate_boundary='本模' WHERE invalidate_boundary IS NULL OR invalidate_boundary=''")
    # 旧库迁移：依赖边表为空但存在核心库/工具层模块时，回填标准依赖边（工具层 -> 核心库）。
    edge_count = conn.execute("SELECT COUNT(*) AS c FROM module_deps").fetchone()["c"]
    if edge_count == 0:
        conn.execute(
            """
            INSERT OR IGNORE INTO module_deps(project_id, upstream_module_id, downstream_module_id)
            SELECT core.project_id, core.id, util.id
            FROM modules core
            JOIN modules util ON util.project_id = core.project_id AND util.path = 'src/util'
            WHERE core.path = 'src/core'
            """
        )
