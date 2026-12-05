"""模块废界（本模/扇出）端到端测试矩阵。

覆盖规格的全部硬条款：
- 两键态/击次/指纹抄前抄后，差值只能解释一种边界；
- 本模只废核心库键，dig-util-02 仍有效、随后普裁命中且击次加一；
- 扇出连依赖键一并作废，再裁 util 不命中、击次不加一；
- 同一份 src/core/x.c 同构再废，把废界拨到对面，util 命运必须反过来；
- 无下游孤叶 solo-mod-leaf 在两档都不被误伤、扇出也只动它自己；
- 构工乙 dig-edge-01 不被甲的扇出误伤；名册往返后甲的两键命运不变；
- 作废未确认即退出：两键态与事件整体退回，不留未确认草稿；
- 冻结时作废手进不去，触及范围停在门外；
- 缓存格键态旁写明本模/扇出；台账逐键事件、编译队逐键任务行对得上；
- 墓碑与复燃不混淆；台账连看两遍触及集合不变；
- 进程重新拉起后废界、模块名、两键态、再裁结果仍可读；
- 一张变更单只贯彻拨定的那一档；另一份只属核心库的源再废，边界不换。
"""
from __future__ import annotations
import importlib

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    db_file = tmp_path / "buildcache.db"
    import app.config as config
    import app.db as dbmod
    monkeypatch.setattr(config, "DB_PATH", db_file)
    monkeypatch.setattr(dbmod, "DB_PATH", db_file, raising=False)
    import app.main as main
    importlib.reload(main)  # 重新触发种子
    return TestClient(main.app)


# ---------- 通用读侧小工具 ----------

def cache_map(client, pid=1):
    rows = client.get(f"/api/缓存格?工程ID={pid}").json()["列表"]
    return {r["key_digest"]: r for r in rows}


def events_of(client, pid=1):
    return client.get(f"/api/台账读?工程ID={pid}").json()["列表"]


def jobs_of(client, pid=1):
    return client.get(f"/api/编译队?工程ID={pid}").json()["列表"]


def drafts_of(client, pid=1):
    return client.get(f"/api/作废手/草稿?工程ID={pid}").json()["列表"]


def set_boundary(client, boundary):
    r = client.post("/api/策钉页", json={"模块废界": boundary})
    assert r.status_code == 200, r.text
    assert r.json()["invalidate_boundary"] == boundary


def snapshot_two_keys(client):
    """抄齐两键的态、击次、指纹三列。"""
    cm = cache_map(client)
    return {
        k: {"state": cm[k]["state"], "hits": cm[k]["hits"], "fp": cm[k]["artifact_fp"],
            "scope": cm[k]["invalidated_scope"]}
        for k in ("dig-core-01", "dig-util-02")
    }


def add_x_c_change(client):
    r = client.post("/api/变更加", json={"工程ID": 1, "路径": "src/core/x.c", "摘要": "dig-core-x-1"})
    assert r.status_code == 200
    chg = r.json()
    assert chg["path"] == "src/core/x.c"  # 核心库变更在变更加里看得见
    return chg


def prepare_confirm(client, path="src/core/x.c", key=None):
    body = {"工程ID": 1, "路径": path}
    if key:
        body["键摘要"] = key
    p = client.post("/api/作废手/起", json=body)
    assert p.status_code == 200, p.text
    draft_id = p.json()["草稿ID"]
    cf = client.post("/api/作废手/认", json={"草稿ID": draft_id})
    assert cf.status_code == 200, cf.text
    return p.json(), cf.json()


# ---------- 1. 本模档 ----------

def test_local_boundary_only_core_invalidated(client):
    set_boundary(client, "本模")
    before = snapshot_two_keys(client)
    assert before == {
        "dig-core-01": {"state": "有效", "hits": 3, "fp": "fp-a11", "scope": ""},
        "dig-util-02": {"state": "有效", "hits": 1, "fp": "fp-b22", "scope": ""},
    }
    add_x_c_change(client)
    prep, confirmed = prepare_confirm(client)

    assert prep["废界"] == "本模"
    assert [k["键摘要"] for k in prep["触及键"]] == ["dig-core-01"]
    after = snapshot_two_keys(client)
    # 差值只能解释本模边界：core 作废且标注本模；util 原封不动。
    assert after["dig-core-01"]["state"] == "作废"
    assert after["dig-core-01"]["scope"] == "本模"
    assert after["dig-core-01"]["hits"] == 3
    assert after["dig-util-02"] == before["dig-util-02"]

    # 台账：只许有 core 作废事件，不得伪造 util 作废事件。
    inv_details = [e["detail"] for e in events_of(client) if e["kind"] == "作废"]
    assert any("dig-core-01" in d and "本模" in d for d in inv_details)
    assert not any("dig-util-02" in d for d in inv_details)
    # 编译队：本模档不得出现 util 的作废任务行。
    inv_jobs = [j for j in jobs_of(client) if j["kind"] == "作废任务"]
    assert [j["target_key"] for j in inv_jobs] == ["dig-core-01"]

    # 随后普裁 util：必须命中，击次 1 -> 2。
    hit = client.post("/api/命中判", json={"工程ID": 1, "键摘要": "dig-util-02"}).json()
    assert hit["命中"] == "是"
    assert cache_map(client)["dig-util-02"]["hits"] == 2

    # 再裁 core 一刀：同档解释——core 已废，不命中、击次不加（仍 3），新格复燃。
    hit2 = client.post("/api/命中判", json={"工程ID": 1, "键摘要": "dig-core-01"}).json()
    assert hit2["命中"] == "否"
    core_rows = [r for r in client.get("/api/缓存格?工程ID=1").json()["列表"]
                 if r["key_digest"] == "dig-core-01"]
    assert any(r["state"] == "作废" for r in core_rows)
    assert any(r["state"] == "有效" for r in core_rows)
    assert all(r["hits"] == 3 for r in core_rows if r["state"] == "作废")
    assert "墓碑提示" in hit2

    # 对照屏深度变化能用触及范围解释：本模只少 core 一格（复燃前的有效深度）。
    verify = client.get("/api/对照屏?工程ID=1").json()
    assert verify["深度"] == 3  # util + solo + 复燃的新 core 格


# ---------- 2. 扇出档 ----------

def test_fanout_boundary_takes_down_util(client):
    set_boundary(client, "扇出")
    before = snapshot_two_keys(client)
    add_x_c_change(client)
    prep, confirmed = prepare_confirm(client)

    assert prep["废界"] == "扇出"
    touched = sorted(k["键摘要"] for k in prep["触及键"])
    assert touched == ["dig-core-01", "dig-util-02"]
    after = snapshot_two_keys(client)
    assert after["dig-core-01"]["state"] == "作废"
    assert after["dig-core-01"]["scope"] == "扇出"
    assert after["dig-util-02"]["state"] == "作废"
    assert after["dig-util-02"]["scope"] == "扇出"
    # 击次都没动。
    assert after["dig-core-01"]["hits"] == before["dig-core-01"]["hits"] == 3
    assert after["dig-util-02"]["hits"] == before["dig-util-02"]["hits"] == 1

    # 台账必须看得出 util 键被触及。
    inv_details = [e["detail"] for e in events_of(client) if e["kind"] == "作废"]
    assert any("dig-core-01" in d and "扇出" in d for d in inv_details)
    assert any("dig-util-02" in d and "扇出" in d for d in inv_details)
    # 编译队 util 任务行须对上被触及。
    inv_jobs = sorted(j["target_key"] for j in jobs_of(client) if j["kind"] == "作废任务")
    assert inv_jobs == ["dig-core-01", "dig-util-02"]

    # 再裁 util：不得命中，击次不得加一。
    miss = client.post("/api/命中判", json={"工程ID": 1, "键摘要": "dig-util-02"}).json()
    assert miss["命中"] == "否"
    util_rows = [r for r in client.get("/api/缓存格?工程ID=1").json()["列表"]
                 if r["key_digest"] == "dig-util-02" and r["state"] == "作废"]
    assert all(r["hits"] == 1 for r in util_rows)

    # 对照屏：扇出少 core+util 两格，深度变化由触及范围解释。
    verify = client.get("/api/对照屏?工程ID=1").json()
    assert verify["深度"] == 2  # solo + 复燃 util 新格


# ---------- 3. 同构再废：拨到对面，命运必须反过来 ----------

def test_isomorphic_reinvalidation_flips_util_fate(client):
    # 先本模：util 活。
    set_boundary(client, "本模")
    add_x_c_change(client)
    prepare_confirm(client)
    assert cache_map(client)["dig-util-02"]["state"] == "有效"

    # 把废界拨到对面，同一份 src/core/x.c 再废一次（此时 core 已无有效格，先让 core 复燃）。
    set_boundary(client, "扇出")
    client.post("/api/命中判", json={"工程ID": 1, "键摘要": "dig-core-01"})
    add_x_c_change(client)
    prep, _ = prepare_confirm(client)
    assert "dig-util-02" in [k["键摘要"] for k in prep["触及键"]]
    assert cache_map(client)["dig-util-02"]["state"] == "作废"

    # 反向再来一遍：拨回本模，让 util 复燃后再废，util 必须保住。
    set_boundary(client, "本模")
    client.post("/api/命中判", json={"工程ID": 1, "键摘要": "dig-util-02"})
    client.post("/api/命中判", json={"工程ID": 1, "键摘要": "dig-core-01"})
    add_x_c_change(client)
    prepare_confirm(client)
    latest_util = [r for r in client.get("/api/缓存格?工程ID=1").json()["列表"]
                   if r["key_digest"] == "dig-util-02"]
    assert any(r["state"] == "有效" for r in latest_util)


# ---------- 4. 孤叶：两档都不得误伤无关键 ----------

def test_solo_leaf_never_touched_by_fanout(client):
    for boundary in ("本模", "扇出"):
        # 全新草稿前先让被废的 core（扇出含 util）复燃，保证每轮都有有效键可废。
        set_boundary(client, boundary)
        add_x_c_change(client)
        prepare_confirm(client)
        solo = cache_map(client)["dig-solo-04"]
        assert solo["state"] == "有效", f"{boundary}档误伤孤叶"
        # 孤叶自己作自己的源：扇出也只能摸到它自己。
        prep = client.post("/api/作废手/起", json={"工程ID": 1, "路径": "src/solo/leaf.c"}).json()
        assert [k["键摘要"] for k in prep["触及键"]] == ["dig-solo-04"]
        client.post("/api/作废手/认", json={"草稿ID": prep["草稿ID"]})
        assert cache_map(client)["dig-solo-04"]["state"] == "作废"
        # 让孤叶复燃，供下一档继续检查。
        client.post("/api/命中判", json={"工程ID": 1, "键摘要": "dig-solo-04"})
        client.post("/api/命中判", json={"工程ID": 1, "键摘要": "dig-core-01"})
        if boundary == "扇出":
            client.post("/api/命中判", json={"工程ID": 1, "键摘要": "dig-util-02"})


# ---------- 5. 构工乙边缘包不被甲扇出误伤 ----------

def test_edge_project_untouched_and_roster_roundtrip(client):
    set_boundary(client, "扇出")
    add_x_c_change(client)
    prepare_confirm(client)

    edge = client.get("/api/缓存格?工程ID=2").json()["列表"]
    assert [(r["key_digest"], r["state"]) for r in edge] == [("dig-edge-01", "有效")]
    # 乙工程台账不应出现任何由甲扇出产生的作废事件。
    assert not [e for e in events_of(client, 2) if e["kind"] in ("作废", "作废确认")]

    # 名册从甲跳进乙再跳回甲：甲两键命运保持原边界（core/util 作废，均标注扇出）。
    _ = client.get("/api/模块?工程ID=2").json()
    back = snapshot_two_keys(client)
    assert back["dig-core-01"]["state"] == "作废" and back["dig-core-01"]["scope"] == "扇出"
    assert back["dig-util-02"]["state"] == "作废" and back["dig-util-02"]["scope"] == "扇出"
    # 乙的模块名仍可读。
    mods_b = [m["name"] for m in client.get("/api/模块?工程ID=2").json()["列表"]]
    assert mods_b == ["边缘包"]


# ---------- 6. 半废未确认：退出即整体退回 ----------

def test_unconfirmed_draft_rolls_back_everything(client):
    set_boundary(client, "扇出")
    before = snapshot_two_keys(client)
    events_before = len(events_of(client))
    jobs_before = len(jobs_of(client))

    prep = client.post("/api/作废手/起", json={"工程ID": 1, "路径": "src/core/x.c"})
    assert prep.status_code == 200
    draft_id = prep.json()["草稿ID"]
    # 草稿期：缓存格、台账、编译队一律没动。
    assert snapshot_two_keys(client) == before
    assert len(events_of(client)) == events_before
    assert len(jobs_of(client)) == jobs_before

    cancel = client.post("/api/作废手/撤", json={"草稿ID": draft_id})
    assert cancel.status_code == 200
    assert snapshot_two_keys(client) == before
    assert len(events_of(client)) == events_before
    # 不留未确认草稿。
    assert not [d for d in drafts_of(client) if d["state"] == "作废未确认"]
    # 撤回后再进作废手：不得被旧草稿挡住。
    again = client.post("/api/作废手/起", json={"工程ID": 1, "路径": "src/core/x.c"})
    assert again.status_code == 200
    client.post("/api/作废手/撤", json={"草稿ID": again.json()["草稿ID"]})
    assert not [d for d in drafts_of(client) if d["state"] == "作废未确认"]


def test_pending_draft_blocks_second_entry(client):
    set_boundary(client, "本模")
    first = client.post("/api/作废手/起", json={"工程ID": 1, "路径": "src/core/x.c"})
    assert first.status_code == 200
    blocked = client.post("/api/作废手/起", json={"工程ID": 1, "路径": "src/core/x.c"})
    assert blocked.status_code == 409
    client.post("/api/作废手/撤", json={"草稿ID": first.json()["草稿ID"]})


# ---------- 7. 冻结：作废手进不去，范围停在门外 ----------

def test_freeze_keeps_invalidation_outside(client):
    client.post("/api/策钉页", json={"冻结": "是"})
    before = snapshot_two_keys(client)
    blocked = client.post("/api/作废手/起", json={"工程ID": 1, "路径": "src/core/x.c"})
    assert blocked.status_code == 409
    assert snapshot_two_keys(client) == before
    assert not drafts_of(client)
    # 命中判同样被冻结拒裁。
    hit = client.post("/api/命中判", json={"工程ID": 1, "键摘要": "dig-util-02"}).json()
    assert hit["结果"] == "冻结拒裁"


# ---------- 8. 进程重拉：废界与命运持久 ----------

def test_restart_persists_boundary_and_fates(tmp_path, monkeypatch):
    import app.config as config
    import app.db as dbmod
    db_file = tmp_path / "buildcache.db"
    monkeypatch.setattr(config, "DB_PATH", db_file)
    monkeypatch.setattr(dbmod, "DB_PATH", db_file, raising=False)
    import app.main as main
    importlib.reload(main)
    c1 = TestClient(main.app)
    set_boundary(c1, "扇出")
    add_x_c_change(c1)
    prepare_confirm(c1)
    fates = snapshot_two_keys(c1)

    # 模拟服务进程重新拉起：重新加载 main（DB 文件不变，seed 因非空而跳过）。
    importlib.reload(main)
    c2 = TestClient(main.app)
    assert c2.get("/api/策钉页").json()["invalidate_boundary"] == "扇出"
    assert snapshot_two_keys(c2) == fates
    mods = [m["name"] for m in c2.get("/api/模块?工程ID=1").json()["列表"]]
    assert mods == ["核心库", "工具层", "孤叶"]
    # 再裁结果仍可读：util 仍不命中。
    miss = c2.post("/api/命中判", json={"工程ID": 1, "键摘要": "dig-util-02"}).json()
    assert miss["命中"] == "否"


# ---------- 9. 台账连看两遍，触及集合不变 ----------

def test_ledger_touch_set_stable_on_reread(client):
    set_boundary(client, "扇出")
    add_x_c_change(client)
    prepare_confirm(client)
    first = sorted(e["detail"] for e in events_of(client) if e["kind"] == "作废")
    second = sorted(e["detail"] for e in events_of(client) if e["kind"] == "作废")
    assert first == second and len(first) == 2
    # 编译队读两遍同样稳定。
    j1 = sorted(j["target_key"] for j in jobs_of(client) if j["kind"] == "作废任务")
    j2 = sorted(j["target_key"] for j in jobs_of(client) if j["kind"] == "作废任务")
    assert j1 == j2 == ["dig-core-01", "dig-util-02"]


# ---------- 10. 一张变更单只贯彻一档；另一份核心库源再废边界不换 ----------

def test_one_change_one_boundary_and_second_core_source(client):
    set_boundary(client, "本模")
    add_x_c_change(client)
    prep, _ = prepare_confirm(client)
    assert prep["废界"] == "本模"
    # 本模单的触及集合里混不进 util。
    assert "dig-util-02" not in [k["键摘要"] for k in prep["触及键"]]

    # 另一份只属于核心库的源 src/core/y.c：不切废界，边界仍是本模，util 不动。
    client.post("/api/命中判", json={"工程ID": 1, "键摘要": "dig-core-01"})  # core 复燃供再废
    r = client.post("/api/变更加", json={"工程ID": 1, "路径": "src/core/y.c", "摘要": "dig-core-y-1"})
    assert r.status_code == 200
    prep2, _ = prepare_confirm(client, path="src/core/y.c")
    assert prep2["废界"] == "本模"
    assert [k["键摘要"] for k in prep2["触及键"]] == ["dig-core-01"]
    assert cache_map(client)["dig-util-02"]["state"] == "有效"


# ---------- 11. 非法废界被拒；预览不落任何东西 ----------

def test_preview_is_side_effect_free_and_boundary_validated(client):
    set_boundary(client, "本模")
    before = snapshot_two_keys(client)
    pv = client.post("/api/作废手/预览", json={"工程ID": 1, "路径": "src/core/x.c"}).json()
    assert pv["废界"] == "本模" and [k["键摘要"] for k in pv["触及键"]] == ["dig-core-01"]
    assert snapshot_two_keys(client) == before
    assert not drafts_of(client)

    bad = client.post("/api/策钉页", json={"模块废界": "全清"})
    assert bad.status_code == 400
    assert client.get("/api/策钉页").json()["invalidate_boundary"] == "本模"
