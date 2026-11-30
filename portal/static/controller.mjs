export const policies = {
  adaptive: "Adaptativa", "least-load": "Menor carga", "least-latency": "Menor latência",
  "round-robin": "Round Robin", random: "Aleatória", manual: "Manual",
};

export async function control(path, method = "GET", body, keepalive = false) {
  const response = await fetch(path, {method, credentials: "omit", redirect: "error", keepalive,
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
        const response = await fetch(url + "/_diag/media", {credentials: "omit", redirect: "error",
          signal: AbortSignal.timeout(1200)});
        ok = response.ok && (normalWan || await response.text() === "mini-cdn-diagnostic-v1\n");
      } catch { /* A falha é uma observação do caminho do navegador. */ }
      return {edge: id, ok, latency_ms: Math.min(5000, performance.now() - start)};
    }));
    await control("/api/observations", "POST", {samples});
  })().finally(() => { probePending = null; });
  return probePending;
}

export function leasePath(route, tail = "") {
  return "/api/sessions/" + route.session_id + tail;
}

export function verifyRoute(route, sources, path, policy) {
  const source = sources.find(source => source.id === route.edge_id && source.id !== "origin");
  const id = /^[a-f0-9]{32}$/;
  if (!source || route.manifest_path !== path || route.policy !== policy || route.base_url !== source.url ||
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

const fmt = (value, unit = "") => value == null ? "Indisponível" :
  new Intl.NumberFormat("pt-BR", {maximumFractionDigits: 2}).format(value) + unit;
const states = {up: "Disponível", down: "Indisponível", unknown: "Sem amostra válida"};

function text(tag, value) {
  const element = document.createElement(tag);
  element.textContent = value;
  return element;
}

export function renderDashboard(snapshot, sources) {
  const destination = document.getElementById("edge-cards");
  const labels = Object.fromEntries(sources.map(source => [source.id, source.label]));
  const last = snapshot.decisions.findLast(row => row.policy === "adaptive" && row.edge_id);
  destination.replaceChildren(...snapshot.edges.map(edge => {
    const node = document.createElement("article");
    node.className = "panel edge-card";
    const data = [
      ["Processo Nginx", states[edge.process.state]],
      ["Entrega diagnóstica", states[edge.delivery.state]],
      ["Idade da sonda interna", fmt(edge.delivery.age_s, " s")],
      ["Latência · navegador", fmt(edge.browser.latency_ms, " ms")],
      ["Latência · clientes virtuais", fmt(edge.generator.latency_ms, " ms")],
      ["TTFB por classe · navegador", fmt(edge.browser.ttfb_ms, " ms")],
      ["TTFB por classe · gerador", fmt(edge.generator.ttfb_ms, " ms")],
      ["Sessões ativas e pausadas", edge.sessions.active + " / " + edge.sessions.paused],
      ["Reservadas e iniciando", edge.sessions.reserved + " / " + edge.sessions.starting],
      ["Conexões ativas", fmt(edge.nginx?.active)],
      ["Lendo / escrevendo / ociosas", edge.nginx ? [edge.nginx.reading, edge.nginx.writing, edge.nginx.waiting].join(" / ") : "Indisponível"],
      ["Requisições/s · Nginx", fmt(edge.nginx?.rps)],
      ["HIT / MISS", edge.media ? edge.media.cache.HIT + " / " + edge.media.cache.MISS : "Indisponível"],
      ["Hit ratio", fmt(edge.media?.hit_ratio == null ? null : 100 * edge.media.hit_ratio, "%")],
      ["Throughput agregado", fmt(edge.media == null ? null : edge.media.bps / 1e6, " Mb/s")],
      ["Corpo entregue", fmt(edge.media?.bytes, " B")],
      ["Erros HTTP nos logs", fmt(edge.media?.errors)],
      ["Timeouts observados · gerador", edge.generator.transfer_n ? fmt(edge.generator.timeouts) : "Indisponível"],
      ["CPU", fmt(edge.cpu_percent, "%")],
      ["Memória", fmt(edge.memory_bytes == null ? null : edge.memory_bytes / 1048576, " MiB")],
      ["Último custo adaptativo", fmt(last?.scores?.[edge.edge_id])],
    ];
    const list = document.createElement("dl");
    list.className = "metrics";
    for (const [name, value] of data) {
      const row = document.createElement("div");
      row.append(text("dt", name), text("dd", value));
      list.append(row);
    }
    const description = fmt(edge.media?.n) + " registros de mídia · " +
      edge.browser.probe_n + " sondas do navegador · " + edge.generator.probe_n + " sondas do gerador";
    node.append(text("h2", labels[edge.edge_id]), text("p", description), list);
    return node;
  }));
  const status = document.getElementById("infra-status");
  status.textContent = "Atualizado " + new Date(snapshot.timestamp_utc).toLocaleTimeString("pt-BR") +
    " · janela de " + snapshot.settings.window_s + " s";
  document.getElementById("decision-history").replaceChildren(...snapshot.decisions.slice(-20).reverse().map(row =>
    text("li", new Date(row.timestamp_utc).toLocaleTimeString("pt-BR") + " · " + row.client_class + " · " +
      policies[row.policy] + " · " + (labels[row.edge_id] ?? "Sem rota") + " · " + row.reason)));
}
