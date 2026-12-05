import React, {useCallback, useEffect, useState} from "react";
import {api} from "../api";

export default function Invalidate() {
  const [list, setList] = useState([]);
  const [drafts, setDrafts] = useState([]);
  const [policy, setPolicy] = useState(null);
  const [path, setPath] = useState("src/core/x.c");
  const [key, setKey] = useState("");
  const [msg, setMsg] = useState("");
  const [draftId, setDraftId] = useState(null);

  const load = useCallback(async () => {
    setList((await api.cache(1)).列表 || []);
    const ds = (await api.invalidateDrafts(1)).列表 || [];
    setDrafts(ds);
    setPolicy(await api.policy());
    // 刷新后自动绑定仍未确认的草稿，避免确认/撤回按钮失效。
    setDraftId((cur) => {
      if (cur && ds.some((d) => d.id === cur && d.state === "作废未确认")) return cur;
      const pending = ds.find((d) => d.state === "作废未确认");
      return pending ? pending.id : null;
    });
  }, []);
  useEffect(() => { load().catch(console.error); }, [load]);

  const body = () => ({工程ID: 1, 路径: path || null, 键摘要: key || null});
  const show = (r) => setMsg(JSON.stringify(r, null, 2));

  const preview = async () => {
    try { show(await api.invalidatePreview(body())); } catch (e) { setMsg(String(e)); }
  };
  const prepare = async () => {
    try {
      const r = await api.invalidatePrepare(body());
      setDraftId(r.草稿ID);
      show(r);
      await load();
    } catch (e) { setMsg(String(e)); }
  };
  const confirm = async () => {
    try {
      show(await api.invalidateConfirm({草稿ID: draftId}));
      setDraftId(null);
      await load();
    } catch (e) { setMsg(String(e)); }
  };
  const cancel = async () => {
    try {
      show(await api.invalidateCancel({草稿ID: draftId}));
      setDraftId(null);
      await load();
    } catch (e) { setMsg(String(e)); }
  };

  const pending = drafts.filter((d) => d.state === "作废未确认");

  return (
    <div>
      <h1>作废手</h1>
      <p className="lead">
        两阶段作废：起手只落「作废未确认」草稿，不碰缓存格与台账；确认后才落键，撤回整体退回。
        废界权威在策钉页，本页只按当前档位执行。
      </p>
      <div className="panel">
        <strong>当前模块废界：{policy?.invalidate_boundary || "…"}</strong>
        <span style={{marginLeft: 12, color: "var(--muted)", fontSize: 13}}>
          本模只废目标模块的键；扇出沿 module_deps 反向边带上下游依赖键。
        </span>
      </div>
      <div className="row">
        <label>源路径<input value={path} onChange={(e) => setPath(e.target.value)} style={{minWidth: 220}} /></label>
        <label>键摘要（可选）<input value={key} onChange={(e) => setKey(e.target.value)} /></label>
        <button className="secondary" onClick={preview}>预览触及范围</button>
        <button onClick={prepare} disabled={pending.length > 0}>起手（落未确认草稿）</button>
        <button onClick={confirm} disabled={!draftId}>确认作废</button>
        <button className="secondary" onClick={cancel} disabled={!draftId}>撤回（整体退回）</button>
        <button className="secondary" onClick={load}>刷新</button>
      </div>
      {pending.length > 0 && (
        <div className="panel" style={{borderColor: "var(--warm)"}}>
          <strong>作废未确认草稿：</strong>
          {pending.map((d) => (
            <span key={d.id} style={{marginLeft: 8}}>
              #{d.id} · 废界 {d.boundary} · 目标 {d.target_path || d.target_key} · 触及 {JSON.parse(d.scope_json).length} 键
            </span>
          ))}
        </div>
      )}
      <div className="panel">
        <table>
          <thead><tr><th>ID</th><th>键</th><th>模块ID</th><th>态</th><th>作废标注（本模/扇出）</th></tr></thead>
          <tbody>{list.map((x) => (
            <tr key={x.id}>
              <td>{x.id}</td><td>{x.key_digest}</td><td>{x.module_id ?? "-"}</td>
              <td>{x.state}</td><td>{x.invalidated_scope || "—"}</td>
            </tr>
          ))}</tbody>
        </table>
      </div>
      <div className="panel">
        <strong>草稿台账</strong>
        <table>
          <thead><tr><th>ID</th><th>态</th><th>废界</th><th>目标</th><th>触及键</th><th>关闭时间</th></tr></thead>
          <tbody>{drafts.map((d) => (
            <tr key={d.id}>
              <td>{d.id}</td><td>{d.state}</td><td>{d.boundary}</td>
              <td>{d.target_path || d.target_key}</td>
              <td>{JSON.parse(d.scope_json).map((s) => s.键摘要).join(", ")}</td>
              <td>{d.closed_at || "—"}</td>
            </tr>
          ))}</tbody>
        </table>
      </div>
      {msg && <div className="msg">{msg}</div>}
    </div>
  );
}
