import {policies} from "./controller.mjs";

const $ = id => document.getElementById(id);
const missing = "Indisponível";
const states = {up:"Disponível", down:"Indisponível", unknown:"Sem amostra"};
const number = new Intl.NumberFormat("pt-BR", {maximumFractionDigits: 2});
const fmt = (value, unit = "") => Number.isFinite(value) ? number.format(value) + unit : missing;
const clock = value => value ? new Date(value).toLocaleTimeString("pt-BR") : "Horário indisponível";
const edgeIds = ["edge-01", "edge-02"];
const labels = {"edge-01":"Edge 01", "edge-02":"Edge 02", origin:"Origin"};
let cacheModes = {};

function say(node, value) {
  if (node.textContent !== value) node.textContent = value;
}

function signal(node, state, value) {
  node.dataset.state = state;
  say(node, value);
}

function text(tag, value) {
  const node = document.createElement(tag);
  node.textContent = value;
  return node;
}

function facts(data) {
  const list = document.createElement("dl");
  list.className = "technical-facts";
  for (const [name, value] of data) {
    const row = document.createElement("div");
    row.append(text("dt", name), text("dd", value ?? missing));
    list.append(row);
  }
  return list;
}

export function initInfrastructure() {
  for (const button of $("infraestrutura").querySelectorAll("[data-inspect-edge]")) {
    button.onclick = () => {
      const detail = $("infra-inspect-" + button.dataset.inspectEdge);
      detail.open = true;
      detail.querySelector("summary").focus({preventScroll:true});
      detail.scrollIntoView({block:"start"});
    };
  }
}

export function configureInfrastructure(config) {
  const address = config.environment === "wan" ? config.sources.find(source => source.id === "origin")?.url : null;
  say($("infra-origin-address"), address ?? "Endereço remoto indisponível nesta configuração");
  if (!config.controller) {
    signal($("infra-controller-state"), "unknown", "Desabilitado neste perfil");
    say($("infra-status"), "Inicie o perfil local do Controller para ver as medições.");
  }
}

export function renderInfraRunner(platform, config, failed) {
  const online = platform?.online && !failed;
  const state = !config?.experiment ? "disabled" : failed ? "down" : !platform ? "unknown" : online ? "up" : "down";
  const runner = {disabled:"Desabilitado neste perfil", unknown:"Aguardando amostra", up:"Disponível", down:"Indisponível"};
  signal($("infra-runner-state"), state, runner[state]);
  const services = online ? Object.keys(platform.inventory?.services ?? {}) : [];
  say($("infra-runner-inventory"), services.length ? services.join(" · ") : "Sem inventário confirmado");
  const upstream = $("infra-lab-upstream");
  const isolated = online && platform.upstream === "http://origin";
  upstream.hidden = !isolated;
  if (isolated) say(upstream, "Recorte experimental isolado · upstream local http://origin.");
  cacheModes = online ? platform.cache_modes ?? {} : {};
  for (const id of edgeIds) {
    const mode = cacheModes[id];
    const cache = $("infra-inspect-" + id).querySelector("[data-cache-mode]");
    if (cache) say(cache, mode ?? missing);
  }
}

export function markInfrastructureUnavailable() {
  const root = $("infraestrutura");
  const previous = root.hasAttribute("data-sampled");
  const wasStale = root.hasAttribute("data-stale");
  root.toggleAttribute("data-stale", previous);
  signal($("infra-controller-state"), "down", "Consulta indisponível");
  say($("infra-status"), previous ? "Controller indisponível · exibindo a última amostra."
    : "Controller indisponível · nenhuma amostra recebida.");
  if (previous && !wasStale) for (const id of edgeIds) {
    for (const badge of [$("infra-" + id + "-state"), $("infra-inspect-" + id).querySelector(".infra-edge-health")]) {
      signal(badge, "unknown", badge.textContent + " (última amostra)");
    }
  }
}

export function renderInfrastructure(snapshot, sources) {
  const root = $("infraestrutura");
  root.toggleAttribute("data-sampled", true);
  root.removeAttribute("data-stale");
  signal($("infra-controller-state"), "up", "Respondendo");
  const last = snapshot.decisions.findLast(row => row.policy === "adaptive" && row.edge_id);
  for (const id of edgeIds) {
    const edge = snapshot.edges.find(row => row.edge_id === id);
    const detail = $("infra-inspect-" + id);
    const summary = detail.querySelector("summary");
    const address = sources.find(row => row.id === id)?.url;
    const process = edge?.process?.state;
    const delivery = edge?.delivery?.state;
    const status = process === "down" ? "Processo indisponível" : "Entrega · " + (states[delivery] ?? states.unknown);
    const health = process === "down" ? "down" : delivery ?? "unknown";
    signal($("infra-" + id + "-state"), health, status);
    signal(summary.querySelector(".infra-edge-health"), health, status);

    const data = [
      ["Endereço configurado", address],
      ["Processo Nginx", states[process] ?? states.unknown],
      ["Entrega diagnóstica", states[delivery] ?? states.unknown],
      ["Idade da sonda interna", fmt(edge?.delivery?.age_s, " s")],
      ["Latência · navegador", fmt(edge?.browser?.latency_ms, " ms")],
      ["Latência · clientes virtuais", fmt(edge?.generator?.latency_ms, " ms")],
      ["TTFB por classe · navegador", fmt(edge?.browser?.ttfb_ms, " ms")],
      ["TTFB por classe · gerador", fmt(edge?.generator?.ttfb_ms, " ms")],
      ["Sessões ativas e pausadas", pair(edge?.sessions?.active, edge?.sessions?.paused)],
      ["Reservadas e iniciando", pair(edge?.sessions?.reserved, edge?.sessions?.starting)],
      ["Conexões ativas", fmt(edge?.nginx?.active)],
      ["Lendo / escrevendo / ociosas", pair(edge?.nginx?.reading, edge?.nginx?.writing, edge?.nginx?.waiting)],
      ["Requisições/s · Nginx", fmt(edge?.nginx?.rps)],
      ["Modo de cache · Runner", cacheModes[id]],
      ["HIT / MISS", pair(edge?.media?.cache?.HIT, edge?.media?.cache?.MISS)],
      ["Hit ratio", fmt(100 * (edge?.media?.hit_ratio ?? NaN), "%")],
      ["Throughput agregado", fmt(edge?.media?.bps == null ? null : edge.media.bps / 1e6, " Mb/s")],
      ["Corpo entregue", fmt(edge?.media?.bytes, " B")],
      ["Erros HTTP nos logs", fmt(edge?.media?.errors)],
      ["Timeouts observados · gerador", edge?.generator?.transfer_n ? fmt(edge.generator.timeouts) : missing],
      ["CPU", fmt(edge?.cpu_percent, "%")],
      ["Memória", fmt(edge?.memory_bytes == null ? null : edge.memory_bytes / 1048576, " MiB")],
      ["Último custo adaptativo", fmt(last?.scores?.[id])],
    ];
    const list = facts(data);
    list.children[13].lastChild.setAttribute("data-cache-mode", "");
    const description = text("p", "Registros de mídia " + fmt(edge?.media?.n) +
      " · sondas do navegador " + fmt(edge?.browser?.probe_n) + " · sondas do gerador " + fmt(edge?.generator?.probe_n));
    detail.querySelector(".infra-edge-body").replaceChildren(description, list);
  }
  say($("infra-status"), "Amostra às " + clock(snapshot.timestamp_utc) + " · janela de " + fmt(snapshot.settings.window_s, " s"));
  const moved = snapshot.decisions.findLast(row => row.previous_edge && row.edge_id && row.previous_edge !== row.edge_id);
  say($("infra-last-move"), moved ? "Última reatribuição · " + (labels[moved.previous_edge] ?? moved.previous_edge) +
    " → " + (labels[moved.edge_id] ?? moved.edge_id) + " · " + clock(moved.timestamp_utc)
    : "Nenhuma reatribuição reportada na amostra disponível.");
  const list = $("decision-history");
  list.replaceChildren(...snapshot.decisions.slice(-20).reverse().map(row => {
    const item = text("li", "");
    item.append(text("strong", (labels[row.edge_id] ?? "Sem rota") + " · " + (policies[row.policy] ?? row.policy ?? missing)),
      text("span", clock(row.timestamp_utc) + " · " + row.client_class + " · " + row.reason));
    return item;
  }));
  $("infra-decisions-empty").hidden = list.childElementCount > 0;
}

function pair(...values) {
  return values.every(Number.isFinite) ? values.map(value => fmt(value)).join(" / ") : missing;
}
