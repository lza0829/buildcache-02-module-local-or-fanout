const BASE = "/api";

async function req(path, opts = {}) {
  const r = await fetch(BASE + path, {
    headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
    ...opts,
  });
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export const api = {
  health: () => req("/健康"),
  overview: (id = 1) => req("/总览?工程ID=" + id),
  projects: () => req("/工程册"),
  modules: (id = 1) => req("/模块?工程ID=" + id),
  changes: (id = 1) => req("/变更加?工程ID=" + id),
  addChange: (body) => req("/变更加", { method: "POST", body: JSON.stringify(body) }),
  jobs: (id = 1) => req("/编译队?工程ID=" + id),
  cache: (id = 1) => req("/缓存格?工程ID=" + id),
  arts: (id = 1) => req("/产物纹?工程ID=" + id),
  policy: () => req("/策钉页"),
  setPolicy: (body) => req("/策钉页", { method: "POST", body: JSON.stringify(body) }),
  hit: (body) => req("/命中判", { method: "POST", body: JSON.stringify(body) }),
  invalidatePreview: (body) => req("/作废手/预览", { method: "POST", body: JSON.stringify(body) }),
  invalidatePrepare: (body) => req("/作废手/起", { method: "POST", body: JSON.stringify(body) }),
  invalidateConfirm: (body) => req("/作废手/认", { method: "POST", body: JSON.stringify(body) }),
  invalidateCancel: (body) => req("/作废手/撤", { method: "POST", body: JSON.stringify(body) }),
  invalidateDrafts: (id = 1) => req("/作废手/草稿?工程ID=" + id),
  half: (id = 1) => req("/半编途?工程ID=" + id),
  halfStart: (body) => req("/半编途/起", { method: "POST", body: JSON.stringify(body) }),
  halfFinish: (body) => req("/半编途/收", { method: "POST", body: JSON.stringify(body) }),
  events: (id = 1) => req("/台账读?工程ID=" + id),
  verify: (id = 1) => req("/对照屏?工程ID=" + id),
  setVerify: (body) => req("/对照屏", { method: "POST", body: JSON.stringify(body) }),
  fp: (body) => req("/指纹核", { method: "POST", body: JSON.stringify(body) }),
};
