import { humanizeAuthError } from './authMessages';

const API_BASE = process.env.REACT_APP_API_BASE || '';
const REQUEST_TIMEOUT_MS = Number(process.env.REACT_APP_REQUEST_TIMEOUT_MS || 300000);
const TOKEN_KEY = 'phoenix_auth_token';

export function getAuthToken() {
  try {
    return localStorage.getItem(TOKEN_KEY) || '';
  } catch (_e) {
    return '';
  }
}

export function setAuthToken(token) {
  try {
    if (!token) localStorage.removeItem(TOKEN_KEY);
    else localStorage.setItem(TOKEN_KEY, String(token));
  } catch (_e) {
    // ignore
  }
}

/* Byte length of a UTF-8 response body, used by the poll hub to report how
   many bytes the client actually pulled (and therefore how much the UI saved
   by polling less).  TextEncoder is guarded because the Jest/jsdom env may
   not expose it; the fallback is a close-enough code-unit count. */
function byteLength(text) {
  if (!text) return 0;
  try {
    if (typeof TextEncoder !== 'undefined') return new TextEncoder().encode(text).length;
  } catch (_e) {
    /* fall through */
  }
  return text.length;
}

function readHeader(res, name) {
  try {
    return (res && res.headers && typeof res.headers.get === 'function' && res.headers.get(name)) || '';
  } catch (_e) {
    return '';
  }
}

/* One HTTP round trip.  Returns the parsed JSON plus the metadata the poll hub
   needs for conditional requests (`ETag` / `Last-Modified`), response bytes and
   HTTP status.  `noThrow` lets the poll hub turn 304/401/5xx into state instead
   of an exception; normal callers keep the throwing `request()` contract. */
async function requestWithMeta(path, { method = 'GET', body, headers, timeoutMs, signal } = {}) {
  const token = getAuthToken();
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs || REQUEST_TIMEOUT_MS);
  let external = null;
  if (signal) {
    external = () => controller.abort();
    if (signal.aborted) controller.abort();
    else signal.addEventListener('abort', external);
  }
  let res;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      method,
      headers: {
        'Content-Type': 'application/json',
        Accept: 'application/json',
        // The browser cache is deliberately bypassed: revalidation is owned by
        // the poll hub (TTL + content hash + ETag when the backend adds one).
        'Cache-Control': 'no-cache',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...(headers || {})
      },
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal: controller.signal
    });
  } catch (e) {
    if (e?.name === 'AbortError') {
      const err = new Error(`request-timeout:${path}`);
      err.code = 'REQUEST_TIMEOUT';
      throw err;
    }
    throw e;
  } finally {
    clearTimeout(timer);
    if (signal && external) signal.removeEventListener('abort', external);
  }
  const text = await res.text();
  let json;
  try {
    json = text ? JSON.parse(text) : null;
  } catch (_e) {
    json = { ok: false, error: 'invalid-json', raw: text };
  }
  return {
    json,
    status: res.status,
    ok: !!res.ok,
    statusText: res.statusText || '',
    bytes: byteLength(text),
    etag: readHeader(res, 'ETag'),
    lastModified: readHeader(res, 'Last-Modified')
  };
}

async function request(path, { method = 'GET', body, headers } = {}) {
  const res = await requestWithMeta(path, { method, body, headers });
  if (!res.ok) {
    const json = res.json;
    let msg = json && typeof json === 'object'
      ? humanizeAuthError(json.error, json.message || res.statusText)
      : res.statusText;
    if (res.status === 429) msg = '系统正忙，请稍后重试';
    const err = new Error(msg);
    err.status = res.status;
    err.payload = json;
    err.retryAfterMs = Number(json?.retryAfterMs) || 2000;
    throw err;
  }
  return res.json;
}

async function chatWithProvider(text, sessionId, extra) {
  const payload = { text, sessionId, ...(extra || {}) };
  delete payload.provider;
  return request('/api/chat', { method: 'POST', body: payload });
}

export const api = {
  authConfig: () => request('/auth/config'),
  authBootstrap: (username, email, password) => request('/auth/bootstrap', { method: 'POST', body: { username, email, password } }),
  authRegister: (username, email, password) => request('/auth/register', { method: 'POST', body: { username, email, password } }),
  authLogin: async (username, password) => {
    const out = await request('/auth/login', { method: 'POST', body: { username, password } });
    if (out?.token) setAuthToken(out.token);
    return out;
  },
  authVerifyRequest: (payload) => request('/auth/verify/request', { method: 'POST', body: payload || {} }),
  authVerify: (payload) => request('/auth/verify', { method: 'POST', body: payload || {} }),
  authForgot: (email) => request('/auth/forgot', { method: 'POST', body: { email } }),
  authReset: (email, token, password) => request('/auth/reset', { method: 'POST', body: { email, token, password } }),
  authMe: () => request('/auth/me'),
  authLogout: async () => {
    const out = await request('/auth/logout', { method: 'POST', body: {} });
    setAuthToken('');
    return out;
  },
  authAdminUsers: () => request('/auth/admin/users'),
  authSetRole: (username, role) => request('/auth/admin/set-role', { method: 'POST', body: { username, role } }),
  opsMonitor: () => request('/api/ops/monitor'),
  opsModules: () => request('/api/ops/modules'),
  opsModuleSet: (id, enabled) => request('/api/ops/modules', { method: 'POST', body: { id, enabled } }),
  opsDatabase: () => request('/api/ops/database'),
  opsDatabaseBackup: () => request('/api/ops/database/backup', { method: 'POST', body: {} }),
  chat: (text, sessionId, extra) => chatWithProvider(text, sessionId, extra),
  arrayChat: (text, sessionId, options) => request('/api/array/chat', { method: 'POST', body: { text, sessionId, options } }),
  visionAnalyze: (imageBase64) => request('/vision/analyze', { method: 'POST', body: { imageBase64 } }),
  // v10.2 I3: head-space visual search (server-side /vision/search, default
  // off).  extra = {galleryDir?, topK?, rebuild?}; a 403 means the flag is off.
  visionSearch: (imageBase64, extra = {}) =>
    request('/vision/search', { method: 'POST', body: { imageBase64, ...(extra || {}) } }),
  // Cached frontend hint: refresh:false never triggers a summary-model call
  // (frontend.hintCacheMs TTL on the server).  The UI must not send refresh:true
  // on a timer.
  contextHint: (payload) => request('/context/hint', { method: 'POST', body: payload || {} }),
  // One read-only aggregation for the sidebar status panel.
  statusPanel: () => request('/api/status/panel'),
  /* Poll-hub primitives (v10.3).  `pollGet` performs a conditional GET: the
     caller passes the cached validator and gets `{notModified:true}` when the
     backend answers 304.  The current Phoenix handlers do not emit ETag /
     Last-Modified yet (see doc/v10.1/frontend_upgrade_20261130.md), so today
     this degrades to a plain GET plus the hub's client-side content diff; no
     behaviour depends on the header being present. */
  pollGet: async (path, { etag, lastModified, timeoutMs } = {}) => {
    const headers = {};
    if (etag) headers['If-None-Match'] = etag;
    if (lastModified) headers['If-Modified-Since'] = lastModified;
    const out = await requestWithMeta(path, { headers, timeoutMs });
    if (out.status === 304) {
      return { notModified: true, status: 304, bytes: 0, etag: out.etag || etag, lastModified: out.lastModified || lastModified };
    }
    if (!out.ok) {
      const json = out.json;
      const msg = json && typeof json === 'object'
        ? humanizeAuthError(json.error, json.message || out.statusText)
        : out.statusText;
      const err = new Error(msg || `http-${out.status}`);
      err.status = out.status;
      err.payload = json;
      throw err;
    }
    return { body: out.json, status: out.status, bytes: out.bytes, etag: out.etag, lastModified: out.lastModified };
  },
  // Small mission payload for polling (state/pressure/rows, no deliverable).
  missionStatusCompact: () => request('/api/mission/status?compact=1'),
  /* The full payload serialises every mission's deliverable + genome and is
     15.9 MB decoded / 5.3 s on 2026-11-30 (66 missions).  The UI MUST NOT
     poll it: it is fetched once per Mission-page visit (5 min in-memory TTL)
     or on explicit request, and the live deliverable is read from the mission
     workspace.  The compact endpoint has no goal text, so goal previews still
     need this one manual fetch. */
  missionStatusFull: () => request('/api/mission/status'),
  // Sandboxed mission workspace: {action:'list'|'read'|'write'|'append', path, missionId}
  missionFile: (payload) => request('/api/mission/file', { method: 'POST', body: payload || {} }),
  // Cheap (<1 KB) liveness/latch probe, only used while the control tab is open.
  safetyEstopStatus: () => request('/api/safety/estop/status'),
  speechAnalyze: (audioBase64) => request('/speech/analyze', { method: 'POST', body: { audioBase64 } }),
  speechIngest: (audioBase64, sessionId, mode) => request('/speech/ingest', { method: 'POST', body: { audioBase64, sessionId, mode } }),
  speechSynthesize: (text, options) => request('/speech/synthesize', { method: 'POST', body: { text, ...(options || {}) } }),
  platformStatus: () => request('/api/platform/status'),
  platformRefresh: () => request('/api/platform/refresh', { method: 'POST', body: {} }),
  platformBudget: () => request('/api/platform/budget'),
  platformConfigPatch: (patch) => request('/api/platform/config', { method: 'PATCH', body: patch || {} }),
  platformPlan: (payload) => request('/api/platform/plan', { method: 'POST', body: payload || {} }),
  platformPlanMobility: (payload) => request('/api/platform/plan/mobility', { method: 'POST', body: payload || {} }),
  platformDispatchCompute: (payload) => request('/api/platform/dispatch/compute', { method: 'POST', body: payload || {} }),
  platformDispatchPeripheral: (payload) => request('/api/platform/dispatch/peripheral', { method: 'POST', body: payload || {} }),
  platformDispatchMobility: (payload) => request('/api/platform/dispatch/mobility', { method: 'POST', body: payload || {} }),
  platformSelfTest: (payload) => request('/api/platform/self-test', { method: 'POST', body: payload || {} }),
  runtimeFeatures: () => request('/api/runtime/features'),
  runtimePatch: (patch) => request('/api/runtime/features', { method: 'PATCH', body: patch || {} }),
  addons: () => request('/api/addons'),
  addonAdd: (type, name) => request('/api/addons/add', { method: 'POST', body: { type, name } }),
  addonRemove: (name) => request('/api/addons/remove', { method: 'POST', body: { name } }),
  studyStatus: () => request('/api/study/status'),
  dialogReset: () => request('/api/learn/dialog/reset', { method: 'POST', body: {} }),
  searchConfig: () => request('/api/search/config'),
  setSearchConfig: (config) => request('/api/search/config', { method: 'PUT', body: config || {} }),
  searchEndpointAdd: (url) => request('/api/search/endpoints/add', { method: 'POST', body: { url } }),
  searchEndpointRemove: (url) => request('/api/search/endpoints/remove', { method: 'POST', body: { url } }),
  getParams: () => request('/api/model/params'),
  setParams: (params) => request('/api/model/params', { method: 'POST', body: params }),
  resetParams: () => request('/api/model/params/reset', { method: 'POST', body: {} }),
  snapshots: () => request('/api/snapshots'),
  snapshotCreate: (name) => request('/api/snapshots/create', { method: 'POST', body: { name } }),
  snapshotRestore: (id) => request(`/api/snapshots/restore/${encodeURIComponent(id)}`, { method: 'POST', body: {} }),
  snapshotDelete: (id) => request(`/api/snapshots/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  systemStatus: () => request('/api/system/status'),
  systemConfig: () => request('/api/system/config'),
  worldStatus: () => request('/world/status'),
  worldState: (sessionId, limit = 8) => request(`/world/state?sessionId=${encodeURIComponent(sessionId)}&limit=${encodeURIComponent(limit)}`),
  worldPhysicsStatus: () => request('/world/physics/status'),
  worldEarthMapImport: (payload) => request('/world/earth-map/import', { method: 'POST', body: payload || {} }),
  worldSimulate: (payload) => request('/world/simulate', { method: 'POST', body: payload || {} }),
  groups: () => request('/api/groups'),
  groupMetrics: (gid) => request(`/api/groups/${encodeURIComponent(gid)}/metrics`),
  requestOnline: (query, options) => request('/api/corpus/online', { method: 'POST', body: { query, options: options || {} } }),
  shards: () => request('/api/shards'),
  robotsList: () => request('/robots/list'),
  robotsIngest: (options) => request('/robots/ingest', { method: 'POST', body: options || {} }),
  robotsRetrain: (options) => request('/api/robots/retrain', { method: 'POST', body: options || {} }),
  testsList: () => request('/api/tests/list'),
  testsCase: (name, content) => request('/api/tests/case', { method: 'POST', body: { name, content } }),
  testsRefresh: () => request('/api/tests/refresh', { method: 'POST', body: {} }),
  exportGraph: (seeds, radius) => request('/api/export/graph', { method: 'POST', body: { seeds, radius } }),
  exportGraphGroup: (groupId, seeds, radius) => request('/api/export/graph/group', { method: 'POST', body: { groupId, seeds, radius } }),
  rlLearn: (cycles) => request('/api/learn/reinforce', { method: 'POST', body: { cycles } }),
  rlLatest: () => request('/api/learn/reinforce/latest'),
  advLearn: (samples) => request('/api/learn/adversarial', { method: 'POST', body: { samples } }),
  advLatest: () => request('/api/learn/adversarial/latest'),
  learnThresholds: (rlEvery, advEvery) => request('/api/learn/thresholds', { method: 'POST', body: { rlEvery, advEvery } }),
  barrierStart: (maliciousThreshold) => request('/api/memebarrier/start', { method: 'POST', body: { maliciousThreshold } }),
  barrierStop: () => request('/api/memebarrier/stop', { method: 'POST', body: {} }),
  barrierStats: () => request('/api/memebarrier/stats'),
  barrierPhraseFeedback: (payload) => request('/api/memebarrier/phrase_feedback', { method: 'POST', body: payload || {} }),
  externalStyleTrainStep: (payload) => request('/api/external_style/train_step', { method: 'POST', body: payload || {} }),
  monitoringStats: () => request('/api/monitoring/stats'),
  monitoringReset: () => request('/api/monitoring/reset', { method: 'POST', body: {} }),
  monitoringTraining: () => request('/api/monitoring/training'),
  monitoringTrainingReset: () => request('/api/monitoring/training/reset', { method: 'POST', body: {} }),
  clusterStatus: () => request('/api/cluster/status'),
  clusterRoute: (payload) => request('/api/cluster/route', { method: 'POST', body: payload || {} }),
  clusterNodes: (payload) => request('/api/cluster/nodes', { method: 'POST', body: payload || {} }),
  clusterFeedback: (payload) => request('/api/cluster/feedback', { method: 'POST', body: payload || {} }),
  dataGovernance: () => request('/api/data/governance'),
  datasetCatalog: () => request('/api/dataset/catalog'),
  datasetRegister: (payload) => request('/api/dataset/register', { method: 'POST', body: payload || {} }),
  datasetActivate: (id) => request('/api/dataset/activate', { method: 'POST', body: { id } }),
  dataCollect: (payload) => request('/api/data/collect', { method: 'POST', body: payload || {} }),
  dataCleaningProfile: (payload) => request('/api/data/cleaning/profile', { method: 'POST', body: payload || {} }),
  optimizerStatus: () => request('/api/optimizer/autonomy/status'),
  optimizerIterate: (payload) => request('/api/optimizer/autonomy/iterate', { method: 'POST', body: payload || {} }),
  perfProfile: (payload) => request('/api/perf/profile', { method: 'POST', body: payload || {} }),
  gnnUpgrade: (payload) => request('/api/gnn/upgrade', { method: 'POST', body: payload || {} }),
  transformerUpgrade: (payload) => request('/api/transformer/upgrade', { method: 'POST', body: payload || {} }),
  transformerModernize: (payload) => request('/api/transformer/modernize', { method: 'POST', body: payload || {} }),
  fineTuningCorpusAdd: (payload) => request('/api/fine_tuning/corpus/add', { method: 'POST', body: payload || {} }),
  fineTuningRun: (payload) => request('/api/fine_tuning/run', { method: 'POST', body: payload || {} }),
  spiderAutonomyStatus: () => request('/api/spider/autonomy/status'),
  spiderAutonomyAdapt: (payload) => request('/api/spider/autonomy/adapt', { method: 'POST', body: payload || {} }),
  missionStatus: () => request('/api/mission/status'),
  missionAssign: (payload) => request('/api/mission/assign', { method: 'POST', body: payload || {} }),
  missionReport: (goalAchieved, missionId) =>
    request('/api/mission/report', { method: 'POST', body: missionId ? { goalAchieved, missionId } : { goalAchieved } }),
  missionReplicate: (payload) => request('/api/mission/replicate', { method: 'POST', body: payload || {} }),
  autonomyInterject: (payload) => request('/api/cognition/autonomy/interject', { method: 'POST', body: payload || {} }),
  autonomyLoop: (payload) => request('/api/cognition/autonomy/loop', { method: 'POST', body: payload || {} }),
  autonomyStatus: () => request('/api/cognition/autonomy/status'),
  estopStatus: () => request('/api/safety/estop/status'),
  estop: (payload) => request('/api/safety/estop', { method: 'POST', body: payload || {} })
};
