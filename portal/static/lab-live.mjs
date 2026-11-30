import {lineChart} from "./charts.mjs";

const $ = id => document.getElementById(id);
const fmt = new Intl.NumberFormat("pt-BR", {maximumFractionDigits: 2});
const number = (n, unit = "") => Number.isFinite(n) ? fmt.format(n) + unit : "—";
const mbps = n => Number.isFinite(n) ? n/1e6 : null;
const mib = n => Number.isFinite(n) ? n/1048576 : null;
const routes = {origin:"Origin direto", "edge-01":"Edge 01", "edge-02":"Edge 02"};
const links = {"client-edge-01":"Cliente–Edge 01", "client-edge-02":"Cliente–Edge 02",
  "client-origin":"Cliente–Origin", "edge-01-origin":"Edge 01–Origin", "edge-02-origin":"Edge 02–Origin"};
const directions = {both:"ida e volta", forward:"ida", reverse:"volta"};
const titles = {cache:"Caminho das requisições e cache", latency:"Atraso aplicado e resposta HTTP",
  bandwidth:"Capacidade do enlace e vazão", impairments:"Jitter, perda e tempos HTTP", abr:"Acesso ao Edge durante o recorte",
  routing:"Distribuição dos consumidores", availability:"Saúde dos caminhos de entrega"};
let chosen;
let rateRun, rateSample;
let rates = [];

function element(tag, value, style) {
  const node = document.createElement(tag);
  if (value != null) node.textContent = value;
  if (style) node.className = style;
  return node;
}

function metric([label, value]) {
  const node = element("div");
  node.append(element("dt", label), element("dd", value));
  return node;
}

export function warmEstimate(media, seconds, budget, window) {
  const clip = seconds + budget.warm_margin_s;
  const duration = media.duration_seconds;
  const covered = Number.isFinite(duration) ? Math.min(clip, duration) : clip;
  const target = media.segment_seconds;
  const profiles = media.qualities.map(quality => ({
    name: quality.profile,
    count: target > 0 ? Math.min(quality.segment_count ?? Infinity, Math.ceil(covered/target)) : null,
    bitrate: quality.average_bandwidth_bps,
  }));
  const objects = profiles.every(q => Number.isFinite(q.count))
    ? 1 + profiles.length + profiles.reduce((a, q) => a + q.count, 0) : null;
  const bytes = profiles.every(q => q.bitrate > 0)
    ? profiles.reduce((a, q) => a + q.bitrate * Math.min(duration ?? Infinity, q.count ? q.count * target : covered)/8, 0) : null;
  const floor = objects !== null && window ? Math.max(0, objects-1)*window.interval_s : null;
  const planningTime = floor == null ? null : floor + objects;
  const blockers = [];
  if (Number.isFinite(duration) && duration < seconds) blockers.push("A mídia termina antes do recorte.");
  if (bytes !== null && bytes > budget.warm_bytes_cap) blockers.push("Os bytes estimados ultrapassam a cota de preparação.");
  if (window?.open && objects !== null) {
    if (objects > window.attempt_limit - window.attempts) blockers.push("As tentativas restantes podem ser insuficientes.");
    if (bytes !== null && bytes + objects*window.margin_bytes > window.byte_limit-window.bytes) {
      blockers.push("Os bytes restantes da janela podem ser insuficientes.");
    }
  }
  if (floor !== null && (floor >= budget.warm_seconds_cap ||
      window.open && floor >= (window.seconds_left ?? window.deadline - Date.now()/1000))) blockers.push("O espaçamento mínimo estimado não cabe no prazo.");
  return {profiles, objects, bytes, floor, planningTime, blockers};
}

export function showWarmEstimate(estimate, budget) {
  const node = $("guide-preparation");
  node.hidden = !estimate;
  if (!estimate) return;
  const variants = estimate.profiles.map(row => row.name + " · cerca de " + number(row.count) + " segmentos").join(" | ");
  node.replaceChildren(element("strong", "Estimativa de preparação"),
    element("p", number(estimate.objects) + " GETs de mídia, incluindo playlists, com verificação HEAD local após o aquecimento."),
    element("p", variants),
    element("p", number(mib(estimate.bytes), " MiB de segmentos") + " · teto de " + number(mib(budget.warm_bytes_cap), " MiB") +
      (estimate.floor == null ? "" : " · pelo menos cerca de " + number(estimate.floor, " s só de espaçamento WAN"))),
    element("p", estimate.planningTime == null
      ? "As playlists confirmam a quantidade antes de transferir os segmentos."
      : "Reserve cerca de " + number(estimate.planningTime, " s") + " com margem de 1 s por GET para a consulta HTTPS. O teto é " +
        number(budget.warm_seconds_cap, " s") + ". Esse planejamento usa o catálogo e pode variar."));
  if (estimate.planningTime >= budget.warm_seconds_cap * .9) {
    node.append(element("p","A margem de tempo é pequena. Encurte o recorte ou selecione uma publicação com menos segmentos."));
  }
  if (estimate.blockers.length) node.append(element("p", estimate.blockers.join(" ") + " Encurte o recorte ou selecione outra publicação."));
}

export function showStages(run, window) {
  const stage = {planned:0, preparing:0, warming:1, running:2, stopping:3, completed:4}[run?.state];
  $("live-phases").replaceChildren(...(!run ? [] : ["Preparar","Aquecer","Demanda","Restaurar"].map((name, i) => {
    const node = element("li", name);
    if (stage === i) node.setAttribute("aria-current", "step");
    if (stage > i && (i !== 1 || run.preparation)) node.className = "finished";
    if (i === 1 && !["D","R"].includes(run.condition)) node.textContent = "Sem aquecimento";
    return node;
  })));
  const card = $("live-preparation");
  const p = run?.preparation;
  card.hidden = !p;
  if (!p) return;
  const progress = element("progress");
  progress.setAttribute("aria-label", "Objetos preparados ou verificados");
  if (p.planned) {
    progress.max = p.planned;
    progress.value = p.stage === "verify" ? p.verified : p.prepared;
  }
  const stages = {playlists:"Lendo playlists", segments:"Transferindo objetos", verify:"Confirmando HITs no Edge", verified:"Cache confirmado"};
  card.replaceChildren(element("strong", stages[p.stage]), progress,
    element("p", number(p.prepared) + (p.planned == null ? "" : " de " + number(p.planned)) + " objetos preparados · " +
      number(p.verified) + " HITs verificados · " + number(mib(p.bytes), " MiB") + (p.latest ? " · " + p.latest : "")));
  if (window) card.append(element("p", "Janela WAN · " + number(window.attempts) + "/" + number(window.attempt_limit) +
    " tentativas · " + number(mib(window.bytes), " MiB") + " contabilizados"));
}

function topology(run, row, view, edge, environment) {
  const tree = element("div", null, "live-tree");
  function node(title, caption, active, style = "") {
    const div = element("div", null, "live-node " + style);
    div.dataset.active = String(Boolean(active));
    div.append(element("strong", title), element("p", caption));
    return div;
  }
  tree.append(node(environment === "wan" ? "Origin · VPS" : "Origin · laboratório",
    row?.destination === "origin" ? "Destino da requisição selecionada" : "Fonte do conteúdo",
    row?.destination === "origin","live-origin"));
  const live = run?.live;
  const observed = row?.observed_edge ?? edge;
  for (const id of ["edge-01","edge-02"]) {
    const holder = element("div", null, "live-branch");
    holder.append(element("div", observed === id && row?.cache_status === "HIT" ? "HIT · objeto entregue pelo cache" : "Enlace com o Origin", "live-link"));
    const health = view?.edges?.find(item => item.edge_id === id);
    const active = Object.values(live?.groups ?? {}).reduce((sum, g) => sum + (g.routes?.[id] ?? 0), 0);
    const card = node(routes[id], health ? "Processo " + health.process.state + " · entrega " + health.delivery.state
      : observed === id && row ? (row.cache_status ?? "Cache sem amostra") : "Entrega de mídia", observed === id);
    card.dataset.treated = String(run?.network?.applied?.link.includes(id) && run?.network?.state === "verified");
    const clients = element("div", null, "live-clients");
    if (live?.groups) {
      clients.append(element("span", active + " ativos"));
      for (const [name, g] of Object.entries(live.groups)) if (g.routes?.[id]) {
        clients.append(element("span", name + " · " + g.routes[id]));
      }
    } else if (edge === id) clients.append(element("span","Fonte escolhida para o player"));
    holder.append(card, clients);
    tree.append(holder);
  }
  if (row?.destination === "origin") tree.append(element("p","Cliente ↔ Origin direto","live-direct"));
  return tree;
}

export function observeLive({lesson, run, view, edge, environment, wan}) {
  const observation = $("live-observation");
  observation.hidden = !lesson || (!run && !view && !edge);
  if (observation.hidden) return;
  const recent = run?.live?.recent ?? [];
  const row = recent.find(item => item.request_id && item.request_id === chosen) ?? recent.at(-1);
  const delivery = Object.values(run?.live?.delivery ?? {});
  const cache = type => delivery.reduce((sum, part) => sum + (part.cache?.[type] ?? 0), 0);
  const demandStart = run?.wan_demand_start;
  const demandEnd = run?.wan_demand_end ?? wan;
  const gateways = demandStart && demandEnd ? demandEnd.attempts - demandStart.attempts : null;
  const network = run?.network;
  const applied = network?.state === "verified" ? network.applied : null;
  $("live-title").textContent = titles[lesson] ?? "Entrega observada";
  $("live-topology").replaceChildren(topology(run, row, view, edge, environment));
  const stats = [];
  if (lesson === "cache") stats.push(["HIT / MISS",delivery.length ? cache("HIT")+" / "+cache("MISS") : "—"],
    ["Consultas WAN na demanda",number(gateways)],["Consultas atribuídas no Origin",number(run?.rounds?.at(-1)?.attribution?.origin?.demand?.requests)]);
  if (["cache","latency","impairments"].includes(lesson)) stats.push(["TTFB selecionado",number(row?.first_body_ms," ms")],
    ["Tempo total selecionado",number(row?.total_ms," ms")]);
  if (["latency","bandwidth","impairments","abr","routing"].includes(lesson)) stats.push(["Condição confirmada",
    applied ? links[applied.link] + " · " + directions[applied.direction] : network?.state === "baseline" ? "Baseline" : "—"],
    ["Atraso por sentido",number(applied?.delay_ms," ms")],["Limite agregado",number(applied?.rate_mbps," Mb/s")]);
  if (lesson === "impairments") {
    const times = recent.filter(r => r.kind === "segment" && Number.isFinite(r.first_body_ms)).map(r => r.first_body_ms);
    const amplitude = times.length > 1 ? Math.max(...times)-Math.min(...times) : null;
    stats.push(["Amplitude do TTFB dos segmentos",number(amplitude," ms")]);
  }
  if (lesson === "impairments") stats.push(["Jitter configurado",number(applied?.jitter_ms," ms")],
    ["Perda configurada",number(applied?.loss_pct,"%")],["Descartes de perfis restaurados",number(run?.network_drops," pacotes")]);
  const aggregate = delivery.length && delivery.every(r => Number.isFinite(r.aggregate_bps))
    ? delivery.reduce((a, r) => a + r.aggregate_bps/1e6, 0) : null;
  if (lesson === "bandwidth") stats.push(["Vazão agregada da demanda",number(aggregate," Mb/s")]);
  $("guide-live").replaceChildren(...stats.map(metric));
  $("live-traffic").hidden = !recent.length;
  const describe = row?.cache_status === "HIT" ? "O Edge entregou este objeto do cache." :
    row?.cache_status === "MISS" ? "O Edge não encontrou este objeto no cache. Consultas à origem são contadas separadamente." : "";
  $("live-request-note").textContent = row ? (routes[row.destination] ?? row.destination) + " · HTTP " +
    (row.status ?? row.error ?? "—") + " · " + describe : "";
  const render = () => observeLive({lesson, run, view, edge, environment, wan});
  $("live-requests").replaceChildren(...recent.slice(-12).reverse().map(item => {
    const button = element("button", item.object + " · " + (item.cache_status ?? item.status ?? "—"), "quiet");
    button.type = "button";
    button.setAttribute("aria-pressed", String(row === item));
    button.disabled = !item.request_id;
    button.onclick = () => { chosen = item.request_id; render(); };
    return button;
  }));
  const charts = [];
  const plot = (title, key, unit, rows = recent) => lineChart(title, rows.map(r =>
    [r.completed_ms/1000, key === "body_bps" ? mbps(r[key]) : r[key]]), unit);
  if (recent.length && ["cache","latency","impairments"].includes(lesson)) charts.push(
    plot("TTFB observado","first_body_ms","ms"), plot("Tempo HTTP por objeto","total_ms","ms"));
  if (recent.length && lesson === "bandwidth") {
    if (rateRun !== run.id) {
      rateRun = run.id; rates = []; rateSample = null;
    }
    const last = recent.at(-1);
    if (Number.isFinite(aggregate) && rateSample !== last.completed_ms) {
      rateSample = last.completed_ms;
      rates = [...rates.slice(-47), [rateSample/1000, aggregate]];
    }
    charts.push(lineChart("Vazão agregada ao longo da demanda", rates, "Mb/s"));
    const clients = [...new Set(recent.map(r => r.client_id))].slice(0,8);
    charts.push(...clients.map(id => plot("Vazão dos segmentos · " + id,"body_bps","Mb/s",
      recent.filter(r => r.client_id === id && r.kind === "segment"))));
  }
  $("live-charts").replaceChildren(...charts);
  const decisions = view?.decisions?.filter(d => lesson === "availability" || d.run_id === run?.live?.run_id) ?? [];
  $("live-decisions").replaceChildren(...(decisions.length && ["availability","routing"].includes(lesson) ? [
    element("h3","Decisões observadas"), ...decisions.slice(-6).reverse().map(d =>
      element("p",(routes[d.edge_id] ?? "Sem rota") + " · " + d.policy + " · " + d.reason))] : []));
}

export function observePlayer({summary: s, series, requests}) {
  $("live-qoe").replaceChildren(...[["Buffer",number(s.buffer_seconds," s")],["Qualidade apresentada",s.played_quality ?? "—"],
    ["Bitrate médio",number(mbps(s.avg_played_bitrate_bps)," Mb/s")],["Vazão do último segmento",number(mbps(s.last_segment_throughput_bps)," Mb/s")],
    ["Interrupções",number(s.stall_count) + " · " + number(s.stall_seconds," s")],["Trocas de qualidade",number(s.quality_switches)]].map(metric));
  $("live-qoe-charts").replaceChildren(
    lineChart("Buffer contínuo",series.map(r => [r.offset_ms/1000,r.buffer_s]),"s"),
    lineChart("Bitrate apresentado",series.map(r => [r.offset_ms/1000,mbps(r.bitrate_bps)]),"Mb/s"),
    lineChart("Vazão dos segmentos",requests.filter(r => r.kind === "segment").map(r => [r.offset_ms/1000,mbps(r.throughput_bps)]),"Mb/s"));
}
