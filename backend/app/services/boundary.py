"""模块废界服务。

废界只有两档，权威来自策钉页 policy.invalidate_boundary：
- 本模：作废停在目标模块自身，依赖它的下游模块缓存键保持有效；
- 扇出：沿 module_deps 反向遍历，把（直接/间接）依赖目标模块的下游模块缓存键一并作废。

作废是两阶段：prepare 只落"作废未确认"草稿，不碰缓存格、不写台账、不产编译队任务；
confirm 才在同一事务内落键、写台账、排任务；cancel 把草稿退回，不留半废。
"""
from __future__ import annotations
import json

from fastapi import HTTPException

from app.db import db
from app.services.common import now, row, rows

BOUNDARY_LOCAL = "本模"
BOUNDARY_FANOUT = "扇出"
DRAFT_PENDING = "作废未确认"
DRAFT_CONFIRMED = "已确认"
DRAFT_CANCELED = "已撤回"


def get_boundary(conn) -> str:
    pol = conn.execute("SELECT invalidate_boundary FROM policy WHERE id=1").fetchone()
    boundary = pol["invalidate_boundary"] if pol else BOUNDARY_LOCAL
    return boundary if boundary in (BOUNDARY_LOCAL, BOUNDARY_FANOUT) else BOUNDARY_LOCAL


def _resolve_module(conn, project_id: int, path: str | None, key_digest: str | None) -> dict:
    """按路径或键摘要定位目标模块。"""
    if path:
        mod = conn.execute(
            "SELECT * FROM modules WHERE project_id=? AND ? LIKE path || '%' ORDER BY LENGTH(path) DESC LIMIT 1",
            (project_id, path),
        ).fetchone()
        if mod:
            return dict(mod)
    if key_digest:
        ent = conn.execute(
            "SELECT * FROM cache_entries WHERE project_id=? AND key_digest=? ORDER BY id DESC LIMIT 1",
            (project_id, key_digest),
        ).fetchone()
        if ent and ent["module_id"] is not None:
            mod = conn.execute(
                "SELECT * FROM modules WHERE id=? AND project_id=?",
                (ent["module_id"], project_id),
            ).fetchone()
            if mod:
                return dict(mod)
    raise HTTPException(status_code=404, detail="找不到目标模块：路径或键摘要无法定位本工程内的模块")


def _fanout_modules(conn, project_id: int, root_module_id: int) -> list[int]:
    """反向遍历依赖边：返回所有（直接/间接）依赖 root 的模块 id，含 root 自身。"""
    deps = rows(
        conn.execute(
            "SELECT upstream_module_id, downstream_module_id FROM module_deps WHERE project_id=?",
            (project_id,),
        ).fetchall()
    )
    reverse: dict[int, list[int]] = {}
    for d in deps:
        reverse.setdefault(d["upstream_module_id"], []).append(d["downstream_module_id"])
    seen = {root_module_id}
    queue = [root_module_id]
    head = 0
    while head < len(queue):
        cur = queue[head]
        head += 1
        for down in reverse.get(cur, []):
            if down not in seen:
                seen.add(down)
                queue.append(down)
    return sorted(seen)


def resolve_scope(conn, project_id: int, module_id: int, boundary: str) -> list[int]:
    """废界 -> 触及模块 id 集合。本模只含自身；扇出含全部下游。"""
    if boundary == BOUNDARY_FANOUT:
        return _fanout_modules(conn, project_id, module_id)
    return [module_id]


def _scope_entries(conn, project_id: int, module_ids: list[int]) -> list[dict]:
    if not module_ids:
        return []
    marks = ",".join("?" for _ in module_ids)
    return rows(
        conn.execute(
            f"SELECT * FROM cache_entries WHERE project_id=? AND state='有效' AND module_id IN ({marks}) ORDER BY id",
            [project_id, *module_ids],
        ).fetchall()
    )


def preview(project_id: int, path: str | None, key_digest: str | None) -> dict:
    """只测算会触及哪些键，不落任何东西。"""
    with db() as conn:
        boundary = get_boundary(conn)
        mod = _resolve_module(conn, project_id, path, key_digest)
        module_ids = resolve_scope(conn, project_id, mod["id"], boundary)
        ents = _scope_entries(conn, project_id, module_ids)
        return {
            "结果": "预览",
            "废界": boundary,
            "目标模块": mod,
            "触及模块ID": module_ids,
            "触及键": [
                {"条目ID": e["id"], "键摘要": e["key_digest"], "模块ID": e["module_id"], "态": e["state"]}
                for e in ents
            ],
        }


def prepare(project_id: int, path: str | None, key_digest: str | None) -> dict:
    """起手：落"作废未确认"草稿。门没进（冻结/已有未确认/无有效键）则原样拒绝，什么都不改。"""
    with db() as conn:
        pol = row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())
        if pol.get("freeze") == "是":
            raise HTTPException(status_code=409, detail="策钉冻结中，作废手进不去：两键触及范围停在门外")
        pending = conn.execute(
            "SELECT COUNT(*) AS c FROM invalidate_drafts WHERE project_id=? AND state=?",
            (project_id, DRAFT_PENDING),
        ).fetchone()["c"]
        if pending:
            raise HTTPException(status_code=409, detail="已有作废未确认草稿：先确认或撤回，不得留下未确认草稿")
        boundary = get_boundary(conn)
        mod = _resolve_module(conn, project_id, path, key_digest)
        module_ids = resolve_scope(conn, project_id, mod["id"], boundary)
        ents = _scope_entries(conn, project_id, module_ids)
        if not ents:
            raise HTTPException(status_code=404, detail="触及范围内没有有效缓存键，作废手进不去")
        scope_payload = [
            {"条目ID": e["id"], "键摘要": e["key_digest"], "模块ID": e["module_id"]} for e in ents
        ]
        cur = conn.execute(
            "INSERT INTO invalidate_drafts(project_id, state, boundary, target_module_id, target_key, target_path, scope_json, at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (
                project_id,
                DRAFT_PENDING,
                boundary,
                mod["id"],
                key_digest or "",
                path or mod["path"],
                json.dumps(scope_payload, ensure_ascii=False),
                now(),
            ),
        )
        draft_id = cur.lastrowid
        return {
            "结果": "作废未确认",
            "草稿ID": draft_id,
            "废界": boundary,
            "目标模块": mod,
            "触及模块ID": module_ids,
            "触及键": scope_payload,
            "说明": "草稿已落，缓存格与台账未动；确认后才真正作废，撤回则整体退回",
        }


def confirm(draft_id: int) -> dict:
    """确认：在同一事务里落键、写台账、排编译队任务。只认本工程自己的草稿。"""
    with db() as conn:
        d = row(conn.execute("SELECT * FROM invalidate_drafts WHERE id=?", (draft_id,)).fetchone())
        if not d:
            raise HTTPException(status_code=404, detail="草稿不存在")
        if d["state"] != DRAFT_PENDING:
            raise HTTPException(status_code=409, detail=f"草稿已是{d['state']}，不能重复确认（墓碑不得复燃）")
        project_id = d["project_id"]
        boundary = d["boundary"]
        scope = json.loads(d["scope_json"])
        t = now()
        touched: list[dict] = []
        for item in scope:
            eid = item["条目ID"]
            ent = conn.execute(
                "SELECT * FROM cache_entries WHERE id=? AND project_id=? AND state='有效'",
                (eid, project_id),
            ).fetchone()
            if not ent:
                continue
            # 缓存格键态旁写明这次是本模还是扇出。
            conn.execute(
                "UPDATE cache_entries SET state='作废', invalidated_scope=? WHERE id=?",
                (boundary, eid),
            )
            # 每个被触及的键一条作废事件；扇出时台账必须看得出 util 键被触及，
            # 本模时不得伪造 util 作废事件。
            conn.execute(
                "INSERT INTO events(project_id, kind, detail, at) VALUES (?,?,?,?)",
                (
                    project_id,
                    "作废",
                    f"{ent['key_digest']}|废界={boundary}|草稿{draft_id}",
                    t,
                ),
            )
            # 编译队逐键留任务行：扇出时 util 的任务行须对上被触及；本模时不得出现 util 任务行。
            conn.execute(
                "INSERT INTO jobs(project_id, change_id, kind, state, cache_hit, target_key, at) "
                "VALUES (?,?,?,?,?,?,?)",
                (project_id, None, "作废任务", "完成", "否", ent["key_digest"], t),
            )
            touched.append({"条目ID": eid, "键摘要": ent["key_digest"], "模块ID": ent["module_id"]})
        conn.execute(
            "UPDATE invalidate_drafts SET state=?, closed_at=? WHERE id=?",
            (DRAFT_CONFIRMED, t, draft_id),
        )
        conn.execute(
            "INSERT INTO events(project_id, kind, detail, at) VALUES (?,?,?,?)",
            (project_id, "作废确认", f"草稿{draft_id}|废界={boundary}|触及{len(touched)}键", t),
        )
        return {
            "结果": "完成",
            "草稿ID": draft_id,
            "废界": boundary,
            "触及键": touched,
            "说明": f"{boundary}作废已落，共{len(touched)}键；范围外缓存键保持原态",
        }


def cancel(draft_id: int) -> dict:
    """撤回：未确认草稿整体退回，两键态和事件都不发生变化。"""
    with db() as conn:
        d = row(conn.execute("SELECT * FROM invalidate_drafts WHERE id=?", (draft_id,)).fetchone())
        if not d:
            raise HTTPException(status_code=404, detail="草稿不存在")
        if d["state"] != DRAFT_PENDING:
            raise HTTPException(status_code=409, detail=f"草稿已是{d['state']}，无需撤回")
        t = now()
        conn.execute(
            "UPDATE invalidate_drafts SET state=?, closed_at=? WHERE id=?",
            (DRAFT_CANCELED, t, draft_id),
        )
        return {"结果": "已撤回", "草稿ID": draft_id, "说明": "未确认即退出，缓存格态与台账原样退回，无半废残留"}


def list_drafts(project_id: int) -> list[dict]:
    with db() as conn:
        return rows(
            conn.execute(
                "SELECT * FROM invalidate_drafts WHERE project_id=? ORDER BY id DESC LIMIT 20",
                (project_id,),
            ).fetchall()
        )
