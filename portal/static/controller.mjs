import {publicFetch} from "./public-access.mjs";
export const policies = {
  adaptive: "Adaptativa", "least-load": "Menor carga", "least-latency": "Menor latência",
  "round-robin": "Round Robin", random: "Aleatória", manual: "Manual",
};

export async function control(path, method = "GET", body, keepalive = false) {
  const response = await publicFetch(path, {method, credentials: "omit", redirect: "error", keepalive,
    signal: AbortSignal.timeout(4000),
    headers: {"X-MiniCDN-Control": "1", ...(body ? {"Content-Type": "application/json"} : {})},
    body: body ? JSON.stringify(body) : undefined});
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw Object.assign(new Error(data.detail || "Controller indisponível."), {status: response.status});
  }
  return response.json();
}

let probeAt = -Infinity;
let probePending;
export async function probeBrowser(sources, normalWan = false) {
  if (probePending) return probePending;
  if (performance.now() - probeAt < 1900) return;
  probeAt = performance.now();
  probePending = (async () => {
    const edges = sources.filter(source => ["edge-01", "edge-02"].includes(source.id));
    const samples = await Promise.all(edges.map(async ({id, url}) => {
      const start = performance.now();
      let ok = false;
      try {
        const response = await publicFetch(url + "/_diag/media", {credentials: "omit", redirect: "error",
          signal: AbortSignal.timeout(1200)});
        ok = response.ok && (normalWan || await response.text() === "mini-cdn-diagnostic-v1\n");
      } catch { /* A falha é uma observação do caminho do navegador. */ }
      return {edge: id, ok, latency_ms: Math.min(5000, performance.now() - start)};
    }));
    await control("/api/observations", "POST", {samples});
  })().finally(() => { probePending = null; });
  return probePending;
}

// Sondas pareadas da própria sessão; não confundem a saúde do Origin com o acesso ao Edge.
export async function probeAccess(sources) {
  const edges = sources.filter(source => ["edge-01", "edge-02"].includes(source.id));
  return Promise.all(edges.map(async ({id, url}) => {
    const start = performance.now();
    let ok = false;
    try {
      const response = await publicFetch(url + "/_diag/access", {credentials:"omit", redirect:"error",
        cache:"no-store", signal:AbortSignal.timeout(2000)});
      ok = response.ok && await response.text() === "mini-cdn-access-v1\n";
    } catch { /* Falha observada, não uma latência inventada. */ }
    return {edge:id, ok, latency_ms:Math.min(5000, performance.now()-start)};
  }));
}

export function leasePath(route, tail = "") {
  return "/api/sessions/" + route.session_id + tail;
}

export function verifyRoute(route, sources, path, policy) {
  const source = sources.find(source => source.id === route.edge_id && source.id !== "origin");
  const id = /^[a-f0-9]{32}$/;
  if (!source || route.manifest_path !== path || route.policy !== policy || route.base_url !== (source.controller_url ?? source.url) ||
      !id.test(route.session_id) || !id.test(route.decision_id) || !Number.isFinite(route.heartbeat_s) ||
      route.heartbeat_s < .2 || route.heartbeat_s > 10) {
    throw new Error("O Controller retornou uma rota fora do contrato.");
  }
  return source;
}

export function transfer(route, row) {
  if (row.error === "cancelled" || row.transport === "browser-cache" || (!row.error && row.transport !== "network")) return;
  if (row.edge_id && row.edge_id !== route.edge_id) return;
  if (row.error && !row.path) return;
  const cacheStates = ["HIT", "MISS", "EXPIRED", "STALE", "UPDATING", "REVALIDATED", "BYPASS", "DISABLED", "NONE"];
  return {
    decision_id: route.decision_id, request_id: /^[a-f0-9]{32}$/.test(row.request_id) ? row.request_id : null,
    status: row.status, cache: cacheStates.includes(row.cache_status) ? row.cache_status : null,
    bytes: row.bytes, ttfb_ms: row.first_byte_ms, total_ms: row.total_ms, body_ms: row.kind === "segment" && row.throughput_bps == null ? null : row.body_ms,
    profile: row.representation, segment: row.kind === "segment",
    outcome: !row.error ? "ok" : row.error === "timeout" ? "timeout" : row.status >= 400 ? "http" : "network",
  };
}
