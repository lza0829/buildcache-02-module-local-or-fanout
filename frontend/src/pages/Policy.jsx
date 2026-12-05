import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Policy() {
  const [p, setP] = useState(null);
  const [msg, setMsg] = useState("");
  const load = async () => setP(await api.policy());
  useEffect(() => { load().catch(console.error); }, []);
  const save = async () => {
    const r = await api.setPolicy({
      上限条数: +p.max_entries,
      TTL分钟: +p.ttl_min,
      自动作废: p.auto_invalidate,
      冻结: p.freeze,
      模块废界: p.invalidate_boundary,
    });
    setP(r);
    setMsg(JSON.stringify(r, null, 2));
  };
  if (!p) return <div>加载中…</div>;
  return (
    <div>
      <h1>策钉页</h1>
      <p className="lead">缓存上限、TTL、自动作废与冻结。模块废界只在此页拨档：本模停在目标模块自身，扇出沿依赖边带上下游。</p>
      <div className="row">
        <label>上限条数<input type="number" value={p.max_entries} onChange={(e) => setP({ ...p, max_entries: e.target.value })} /></label>
        <label>TTL分钟<input type="number" value={p.ttl_min} onChange={(e) => setP({ ...p, ttl_min: e.target.value })} /></label>
        <label>自动作废
          <select value={p.auto_invalidate} onChange={(e) => setP({ ...p, auto_invalidate: e.target.value })}>
            <option>是</option><option>否</option>
          </select>
        </label>
        <label>冻结
          <select value={p.freeze} onChange={(e) => setP({ ...p, freeze: e.target.value })}>
            <option>否</option><option>是</option>
          </select>
        </label>
        <label>模块废界
          <select value={p.invalidate_boundary} onChange={(e) => setP({ ...p, invalidate_boundary: e.target.value })}>
            <option value="本模">本模（只废目标模块）</option>
            <option value="扇出">扇出（连带依赖它的下游）</option>
          </select>
        </label>
        <button onClick={save}>保存</button>
      </div>
      <div className="panel">
        <strong>当前废界：{p.invalidate_boundary}</strong>
        <p className="lead" style={{ margin: "8px 0 0" }}>
          工具层声明依赖核心库。本模档作废核心库时 dig-util-02 保持有效、普裁仍命中且击次加一；
          扇出档 dig-util-02 一并作废、再裁不命中且击次不加。构工乙的 dig-edge-01 与无下游孤叶不在甲的触及范围内。
        </p>
      </div>
      {msg && <div className="msg">{msg}</div>}
    </div>
  );
}
