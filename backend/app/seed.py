from __future__ import annotations
from datetime import datetime, timezone
from app.db import db, init_schema


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def seed_if_empty() -> None:
    with db() as conn:
        init_schema(conn)
        n = conn.execute("SELECT COUNT(*) AS c FROM projects").fetchone()["c"]
        if n:
            return
        t = now()
        conn.execute("INSERT INTO projects(id, name, active) VALUES (1, '构工甲', '是')")
        conn.execute("INSERT INTO projects(id, name, active) VALUES (2, '构工乙', '是')")
        conn.executemany(
            "INSERT INTO modules(id, project_id, name, path) VALUES (?,?,?,?)",
            [
                (1, 1, "核心库", "src/core"),
                (2, 1, "工具层", "src/util"),
                (3, 2, "边缘包", "pkg/edge"),
                # 无下游的孤叶：扇出档也只能动它自己，不能误伤无关键。
                (4, 1, "孤叶", "src/solo"),
            ],
        )
        # 依赖边：工具层(2) 依赖 核心库(1)。核心库被作废时，扇出档沿反向边摸到工具层。
        conn.execute(
            "INSERT INTO module_deps(project_id, upstream_module_id, downstream_module_id) VALUES (1, 1, 2)"
        )
        conn.execute(
            "INSERT INTO policy(id, max_entries, ttl_min, auto_invalidate, freeze, invalidate_boundary) "
            "VALUES (1, 8, 60, '是', '否', '本模')"
        )
        conn.executemany(
            "INSERT INTO cache_entries(id, project_id, key_digest, artifact_fp, size_kb, hits, state, at, module_id, invalidated_scope) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            [
                (1, 1, "dig-core-01", "fp-a11", 420, 3, "有效", t, 1, ""),
                (2, 1, "dig-util-02", "fp-b22", 180, 1, "有效", t, 2, ""),
                (3, 2, "dig-edge-01", "fp-c33", 260, 0, "有效", t, 3, ""),
                (4, 1, "dig-solo-04", "fp-d44", 90, 0, "有效", t, 4, ""),
            ],
        )
        conn.executemany(
            "INSERT INTO artifacts(id, project_id, job_id, name, fingerprint, size_kb, at) VALUES (?,?,?,?,?,?,?)",
            [
                (1, 1, None, "core.o", "fp-a11", 420, t),
                (2, 1, None, "util.o", "fp-b22", 180, t),
                (3, 2, None, "edge.o", "fp-c33", 260, t),
                (4, 1, None, "solo.o", "fp-d44", 90, t),
            ],
        )
        conn.execute(
            "INSERT INTO verify_proj(id, project_id, kind, projection, at) VALUES (1, 1, '缓存深度', '深度正常可复用', ?)",
            (t,),
        )
        conn.execute(
            "INSERT INTO events(project_id, kind, detail, at) VALUES (1, '种子', '初始缓存四格：核心库/工具层/孤叶在甲，边缘包在乙', ?)",
            (t,),
        )
