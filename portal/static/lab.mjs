import {publicFetch} from "./public-access.mjs";
import {control, policies} from "./controller.mjs";
import {interventionMarkers, lineChart} from "./charts.mjs";
import {mediaPath} from "./network.mjs";

import {paintIcons} from "./interface-icons.mjs";
import {observeLive, showStages, showWarmEstimate, warmEstimate} from "./lab-live.mjs";
import {guidePlan, guides, unavailable} from "./lab-guides.mjs";
import {createClientsView} from "./clients.mjs";
import {renderInfraRunner} from "./infrastructure.mjs";

const $ = id => document.getElementById(id);
const num = id => Number($(id).value);
const finish = new Set(["completed", "failed", "cancelled"]);
const names = {planned: "Planejado", preparing: "Preparando", warming: "Aquecendo",
  running: "Executando", stopping: "Encerrando", completed: "Concluído", failed: "Falhou", cancelled: "Cancelado"};
const fmt = new Intl.NumberFormat("pt-BR", {maximumFractionDigits: 2});
const show = (n, unit = "") => Number.isFinite(n) ? fmt.format(n) + unit : "Indisponível";
const fields = {clients: "lab-clients", connections: "lab-connections", rps: "lab-rps",
  mib: "lab-mib", duration_s: "lab-duration"};
const DATA_FILES = ["manifest.json", "summary.json", "trace.json", "requests.csv", "requests.json",
  "requests.jsonl", "resources.json", "clients.json", "events.json", "warm.json", "cache.json",
  "origin.jsonl", "edges.jsonl", "attribution.json", "browser-requests.json", "w2.json", "w2-controller-final.json", "preparation.json", "corpus.json", "network.json", "controller.json",
  "routing.json", "wan-demand-start.json", "wan.json", "tcp.json"];
let cfg = null;
let state = null;
let platform = null;
let draft = [];
let plannedNetwork = [];
let imported = null;
let catalogue = new Map();
let refreshInFlight = false;
let actionInFlight = false;
let clientsReadFailure = null;
let history = [];
let historySignature = "";
let resultSequence = 0;
let resultRefresh = "";
let lastPanelAge = null;
let currentGuide = null;
let guideValues = {};
let guideSignature = "";
let reviewedGuide = null;
let guideRun = null;
let wanReview = false;
let preferredResult = null;

let reviewedPreparation;
let controllerView;
let editedNetworkRun;
let pendingNetwork;
let quickKey;
let preparedSignature;
let quick;
let quickTool;
let quickPlayback;
let quickBusy = false;
let quickRun;
let wantedClients;
let postingClients = false;
let quickHealth = {};
let previousRouting;
let lastQuickNetwork;
const quickLinks = {"client-edge1":"client-edge-01", "client-edge2":"client-edge-02",
  "edge1-origin":"edge-01-origin", "edge2-origin":"edge-02-origin", "client-origin":"client-origin"};
const quickEdges = {edge1:"edge-01", edge2:"edge-02", auto:"automatic", origin:"origin"};
const quickPolicies = {adaptive:"adaptive", latency:"least-latency", load:"least-load", "round-robin":"round-robin", random:"random"};
const networkTools = ["abr","band","lat","jit","loss","routing"];

function setScenarioMenu(open) {
  $("lab-scenario-toggle").setAttribute("aria-expanded", String(open));
}

export function showTechnicalArea(target) {
  $("advanced-drawer").hidden = true;
  for (const id of ["laboratorio", "clientes"]) {
    const area = $(id);
    area.hidden = target !== id;
    if (id === target && area.parentElement !== $("conteudo")) {
      $("conteudo").insertBefore(area, $("resultados"));
    }
  }
  $("laboratorio").toggleAttribute("data-dedicated", target === "laboratorio");
  if (target === "laboratorio" && quickKey === "prepare") {
    quickKey = "advanced";
    syncButtons();
  }
}

export function openQuick(key) {
  if (cfg?.public_demo) return;
  const drawer = $("advanced-drawer");
  if (!drawer) return;
  const lab = $("laboratorio");
  lab.removeAttribute("data-dedicated");
  drawer.append(lab, $("clientes"));
  drawer.hidden = false;
  lab.hidden = false;
  $("clientes").hidden = key === "prepare";
  quickKey = key;
  drawer.dataset.context = key;
  const heading = $("advanced-heading");
  heading.textContent = key === "prepare" ? "Preparar aula" : "Avançado";
  $("advanced-description").textContent = key === "prepare"
    ? "Revise um recorte e acompanhe a preparação para usar o vídeo em aula."
    : "Campanhas e configurações experimentais.";
  $("w2-lab").open = key === "advanced";
  $("prepare-context").hidden = key !== "prepare";
  if (key === "prepare") {
    selectGuide("abr");
    renderPreparationContext();
  }
  heading.focus({preventScroll:true});
  drawer.scrollIntoView({block:"start"});
  syncQuick();
}

export function setQuickPlayback(next) {
  const previous = quickPlayback;
  quickPlayback = next;
  if (previous && (!next || previous.session !== next.session || previous.source !== next.source)) {
    if (platform?.quick?.network?.session === previous.session) {
      void act({op:"quick-release", payload:{tool:"all",session:previous.session}}).catch(error => {
        quick?.setFeedback(error.message);
      });
    }
  }
  if (quickTool === "abr") quick?.setFeedback(quickHelp());
  syncQuick();
}

function quickHelp() {
  if (networkTools.includes(quickTool) && quickTool !== "routing" && !platform?.netem?.available) return "Aguardando NetEm do laboratório.";
  if (quickTool === "clients") return "Os contadores mostram consumidores efetivamente ativos.";
  if (quickTool === "abr") {
    if (quickPlayback?.source === "origin" && cfg.environment === "wan") return "O Origin direto está fora do enlace local. Troque para um Edge para aplicar banda.";
    if (!quickPlayback) return "Dê play para aplicar banda ao caminho de entrega.";
  }
  const network = platform?.quick?.network;
  if (network) return "Confirmado no kernel · " + profileName(network.profile);
  return quickTool === "cache" ? "Solicite duas vezes o primeiro segmento da mídia selecionada." : "Aguardando comando.";
}

function syncQuick() {
  if (!quick) return;
  const active = platform?.active;
  const current = platform?.quick?.network;
  const report = platform?.quick?.clients;
  const group = report?.groups?.quick;
  const video = $("video");
  const virtual = group?.active ?? (platform?.online && !report ? 0 : null);
  const browserActive = !!quickPlayback && !video.paused && !video.ended;
  const budget = platform?.quick?.wan_budget;
  const routes = group?.routes ?? {};
  drawConsumerPaths(browserActive ? quickPlayback.source : null,
    platform?.online && clientsReadFailure !== "platform" ? (report ? group?.routes ?? null : {}) : null, current?.profile);
  const lastReport = report ?? platform?.quick?.last_clients;
  const http = Object.values(lastReport?.delivery ?? {}).reduce((counts, edge) => {
    counts.hit += edge.cache?.HIT ?? 0;
    counts.miss += edge.cache?.MISS ?? 0;
    return counts;
  }, {hit:0,miss:0});
  const cacheRun = quickRun === state?.id ? state : null;
  const samples = cacheRun?.live?.recent ?? [];
  const row = samples.at(-1);
  quick.update({
    applied:current?.profile ? profileName(current.profile) : null,
    cache:row?.cache_status ?? (row ? "Inconclusivo" : null), totalMs:row ? show(row.total_ms," ms") : null,
    virtual, real:Number(browserActive), total:virtual === null ? null : virtual + Number(browserActive),
    distribution:"Virtuais · Origin " + (routes.origin ?? 0) + " · Edge 01 " + (routes["edge-01"] ?? 0) + " · Edge 02 " + (routes["edge-02"] ?? 0) +
      (lastReport ? " · Cache " + http.hit + " HIT / " + http.miss + " MISS" : "") +
      (group?.starting ? " · Iniciando " + group.starting : "") +
      (group?.failed ? " · Falhas " + group.failed + " (" + Object.keys(group.errors ?? {}).join(", ") + ")" : "") +
      (group?.completed ? " · Concluídos " + group.completed : "") +
      (!report && lastReport?.reason ? " · Último: " + lastReport.reason : "") +
      (platform?.quick?.error ? " · " + platform.quick.error : ""),
    budget:budget ? (budget.window_left_s > 0 ? "WAN · " + budget.attempts_left + " tentativas · " +
      show(budget.bytes_left/1048576," MiB") + " restantes" : "Teto WAN · " + budget.attempts + " tentativas · " + budget.mib + " MiB") : null,
    ...quickHealth,
  });
  syncQuickDemand();
  const linkControl = $("quick-controls").querySelector('[data-value="link"]');
  const usesCurrentPath = quickTool === "abr" || linkControl?.value === "player";
  $("quick-context").hidden = !(usesCurrentPath && quickPlayback?.source === "origin" && cfg.environment === "wan"
    && !(cfg.public_origin_latency && ["lat", "band"].includes(quickTool)));
  renderPrepared(!$("advanced-drawer").hidden, active);
  renderW2();
  const blocked = !platform?.online || quickBusy ||
    (quickTool === "clients" && Boolean(platform?.active)) ||
    (networkTools.includes(quickTool) && quickTool !== "routing" && !platform?.netem?.available);
  const apply = $("quick-controls").querySelector("[data-apply]");
  if (apply) apply.disabled = quickTool !== "health" && blocked;
  if (quickTool === "cache" && row && !quickBusy) {
    quick.setFeedback(samples.map(r => r.cache_status ?? "Inconclusivo").join(" → ") +
      " · " + show(row.total_ms," ms") + (cacheRun?.reason ? " · " + cacheRun.reason : ""));
  } else if (quickTool === "cache" && cacheRun?.reason && !quickBusy) quick.setFeedback(cacheRun.reason);
  if (!quickBusy && (current?.confirmed_epoch ?? null) !== lastQuickNetwork) {
    if (networkTools.includes(quickTool) && (current || lastQuickNetwork)) {
      quick.setFeedback(current ? "Confirmado no kernel · " + profileName(current.profile) :
        "Baseline restaurado pelo executor.");
    }
    lastQuickNetwork = current?.confirmed_epoch ?? null;
  }
}

function drawConsumerPaths(source, routes, profile) {
  const panel = $("consumer-paths");
  panel.replaceChildren(...[["origin","Origin"],["edge-01","Edge 01"],["edge-02","Edge 02"]].map(([id,label]) => {
    const card = document.createElement("div");
    const title = document.createElement("strong");
    const count = document.createElement("p");
    title.textContent = label;
    count.textContent = "Navegador " + Number(source === id) +
      " · Virtuais " + (routes ? routes[id] ?? 0 : "indisponível");
    card.append(title,count);
    return card;
  }));
  const shared = $("consumer-link");
  const sharedLink = source && profile?.link === "client-" + source &&
    (source !== "origin" || cfg?.public_origin_latency === true);
  const delivery = profile?.direction === "reverse" || profile?.direction === "both";
  shared.hidden = !sharedLink || !delivery || !profile?.rate_mbps || !(routes?.[source] > 0);
  if (!shared.hidden) shared.textContent = "Player e gerador passam pela mesma fila · " + profileName(profile) + ". A vazão real aparece nas medições.";
}

function syncQuickDemand() {
  if (quickTool !== "clients") return;
  const group = platform?.quick?.clients?.groups?.quick;
  if (!postingClients && !wantedClients) {
    const live = (group?.active ?? 0) + (group?.starting ?? 0);
    const count = cfg.environment === "wan" && platform?.quick?.clients?.status === "running" && group
      ? live : platform?.quick?.target ?? group?.configured ?? 0;
    quick.update({count});
  }
  const locked = !platform?.online || Boolean(platform?.active) || quickBusy;
  const rawCap = platform?.quick?.wan_budget?.clients ?? 8;
  const cap = cfg?.public_demo ? Math.min(4, rawCap) : rawCap;
  const selection = platform?.quick?.selection;
  const dest = $("quick-controls").querySelector('[data-value="edge"]');
  const policy = $("quick-controls").querySelector('[data-value="policy"]');
  if (selection && !postingClients && !wantedClients) {
    if (dest) dest.value = Object.keys(quickEdges).find(k => quickEdges[k] === selection.destination) ?? "auto";
    if (policy) policy.value = Object.keys(quickPolicies).find(k => quickPolicies[k] === selection.policy) ?? "adaptive";
  }
  if (dest) dest.disabled = locked || postingClients || Boolean(selection);
  if (policy) policy.disabled = locked || postingClients || Boolean(selection) || dest?.value !== "auto";
  const desired = Number($("quick-controls").querySelector("[data-count-view]")?.textContent);
  for (const input of $("quick-controls").querySelectorAll("[data-count]")) {
    input.disabled = locked || (input.dataset.count === "1" ? desired >= cap : desired <= 0);
  }
}

function demonstrationAsset() {
  const rows = [...catalogue.values()].filter(row => row.asset.media_id === $("asset").value);
  return (rows.find(row => row.asset.profile === $("quality").value) ?? rows.at(-1))?.asset;
}

async function submitQuick(edge) {
  const asset = demonstrationAsset();
  if (!asset) throw new Error("Escolha um vídeo no player.");
  if (cfg.environment === "wan" && quickPlayback) {
    throw new Error("Encerre a reprodução para usar a zona de cache isolada da WAN.");
  }
  if (cfg.environment === "wan" && !platform?.wan?.open) {
    $("quick-consent").append($("lab-wan-consent"));
    wanReview = true;
    showWanConsent();
    throw new Error("Autorize a janela de tráfego para preparar a zona de teste.");
  }
  const spec = {schema_version:2, environment:cfg.environment, condition:"C", mode:"exploratory",
    browser:false, repetitions:1, network_plan:[], object_demo:{...asset, edge},
    load:{schema_version:1, name:"guia-cache-objeto", seed:46, retries:0, groups:[],
      global_limits:{clients:1, connections:1, rps:1, mib:24, duration_s:30}}};
  quickRun = await submit(spec);
  quick.setFeedback("Aguardando as duas leituras na mesma zona de cache.");
}

function profileForQuick(tool, parameters) {
  const viaPlayer = tool === "abr" || parameters.link === "player";
  if (viaPlayer && !quickPlayback) throw new Error("Inicie a reprodução para usar o enlace do player.");
  const source = quickPlayback?.source;
  const link = tool === "routing" ? "client-" + quickEdges[parameters.target] :
    viaPlayer ? source === "origin" ? "client-origin" : "client-" + source : quickLinks[parameters.link];
  if (!link) throw new Error("Selecione um enlace.");
  const direction = tool === "routing" ? "both" :
    tool === "lat" ? {both:"both",delivery:"reverse",request:"forward"}[parameters.direction] : "reverse";
  const rate = ["abr","band"].includes(tool) ? parameters.mbps || null : null;
  const delay = ["lat","jit","routing"].includes(tool) ? parameters.delay : 0;
  const jitter = tool === "jit" ? parameters.jitter : 0;
  const loss = tool === "loss" ? parameters.loss : 0;
  const profile = {schema_version:1,link,direction,delay_ms:delay,jitter_ms:jitter,
    distribution:jitter ? "normal" : "uniform",loss_pct:loss,rate_mbps:rate,
    queue_packets:1000,duration_s:180,offset_s:0,seed:null};
  return {profile, session:viaPlayer ? quickPlayback.session : null, shaped:!!(delay || jitter || loss || rate)};
}

async function applyQuickNetwork(tool, parameters) {
  const {profile,session,shaped} = profileForQuick(tool, parameters);
  const originQuick = cfg.public_origin_latency && ["lat", "band"].includes(tool) && profile.link === "client-origin";
  if (cfg.environment === "wan" && !platform.wan_experiment && !profile.link.startsWith("client-edge-") && !originQuick) {
    throw new Error("Este enlace não passa pela bridge controlada no acesso HTTPS direto. Use um Edge para controlar a entrega.");
  }
  const active = platform.active;
  if (active?.state === "running" && active.mode === "exploratory") {
    const duration = Math.floor(active.demand_remaining_s ?? 0)-2;
    if (shaped && duration < 1) throw new Error("A rodada já está terminando.");
    await act({op:shaped ? "network-apply" : "network-reset",run_id:active.id,
      ...(shaped && {payload:{...profile,duration_s:duration}})});
    const snapshot = await wait(() => control("/api/lab/runs/" + active.id), r =>
      finish.has(r.state) || (shaped ? r.network?.state === "verified" &&
        Object.keys(profile).every(key => key === "duration_s" || r.network.applied?.[key] === profile[key]) :
        r.network?.state === "baseline"),45);
    if (finish.has(snapshot.state)) throw new Error(snapshot.reason ?? "A rodada terminou.");
    return shaped ? "Confirmado no kernel · " + profileName(profile) : "Baseline confirmado.";
  }
  const result = await act({op:shaped ? "quick-network" : "quick-reset",
    payload:shaped ? {tool,session,profile} : {tool,session}});
  if (shaped && session && (quickPlayback?.session !== session || "client-" + quickPlayback.source !== profile.link &&
      !(quickPlayback.source === "origin" && profile.link === "client-origin"))) {
    await act({op:"quick-release",payload:{tool:"all",session}});
    return "Sessão encerrada ou rota alterada. Baseline restaurado.";
  }
  return result.network ? "Confirmado no kernel · " + profileName(result.network.profile) : "Baseline confirmado.";
}

async function changeQuickClients(parameters) {
  wantedClients = parameters;
  if (postingClients) return;
  postingClients = true;
  try {
    while (wantedClients) {
      const desired = wantedClients;
      wantedClients = null;
      const selection = platform?.quick?.selection;
      const rows = [...catalogue.values()].filter(row => row.asset.media_id === $("asset").value);
      const low = rows.find(row => row.asset.profile === "360p")?.asset;
      const asset = selection?.asset ?? (cfg.environment === "wan" && $("quality").value === "auto" ? low : null) ?? demonstrationAsset();
      if (!asset && desired.count) throw new Error("Escolha um vídeo no player.");
      quick.setFeedback("Aguardando confirmação de " + desired.count + " cliente(s).");
      const result = await act(!desired.count ? {op:"quick-reset",payload:{tool:"clients",session:null}} :
        {op:"quick-clients",payload:{count:desired.count, destination:quickEdges[desired.edge],
          policy:quickPolicies[desired.policy] ?? "adaptive", asset}});
      const group = result.clients?.groups?.quick;
      const target = result.target ?? group?.configured ?? 0;
      if (!wantedClients) quick.update({count:target});
      quick.setFeedback(desired.count ? target + " cliente(s) solicitado(s). Acompanhe o contador de ativos." :
        "Clientes rápidos encerrados.");
    }
  } catch (error) {
    wantedClients = null;
    quick.update({count:platform?.quick?.target ?? 0});
    quick.setFeedback(error.message);
  } finally {
    postingClients = false;
  }
}

async function quickCommand({tool,action,parameters}) {
  if (tool === "clients" && action !== "restore-all") {
    if (!quickBusy) await changeQuickClients(action === "restore" ? {count:0} : parameters);
    return;
  }
  if (quickBusy) return;
  quickBusy = true;
  quick.setFeedback("Aguardando o executor…");
  syncQuick();
  try {
    if (action === "restore-all" || action === "restore") {
      if (action === "restore-all" && postingClients) {
        wantedClients = null;
        await wait(async () => postingClients, pending => !pending, 60);
      }
      const active = platform?.active;
      if (active?.state === "running" && active.mode === "exploratory") {
        await act({op:"network-reset",run_id:active.id});
        await wait(() => control("/api/lab/runs/" + active.id), row =>
          row.network?.state === "baseline" || finish.has(row.state) && row.network_restored,45);
        quick.setFeedback("Baseline confirmado pelo executor.");
      } else {
        const result = await act({op:"quick-reset",payload:{tool:action === "restore-all" ? "all" : tool,session:null}});
        quick.setFeedback(result.network ? "Outro tratamento continua aplicado · " + profileName(result.network.profile) : "Restaurado pelo executor.");
      }
      if ((tool === "routing" || action === "restore-all") && previousRouting !== undefined) {
        $("policy").value = previousRouting;
        previousRouting = undefined;
      }
    } else if (tool === "cache") await submitQuick(quickEdges[parameters.edge]);
    else if (tool === "health") {
      const dashboard = await control("/api/edges");
      const note = edge => edge ? ({up:"Disponível",down:"Indisponível",unknown:"Sem amostra"}[edge.process?.state] ?? "Sem amostra") : null;
      quickHealth = {edge1:note(dashboard.edges.find(e=>e.edge_id==="edge-01")),
        edge2:note(dashboard.edges.find(e=>e.edge_id==="edge-02"))};
      quick.update(quickHealth);
      quick.setFeedback("Saúde do processo observada pelo Controller. Abra CDN para ver o diagnóstico de entrega.");
    } else {
      const message = tool === "routing" && !parameters.delay && !platform?.netem?.available ?
        "Política definida para novas sessões automáticas." : await applyQuickNetwork(tool, parameters);
      if (tool === "routing") {
        previousRouting ??= $("policy").value;
        $("policy").value = quickPolicies[parameters.policy];
        quick.setFeedback(!parameters.delay && !platform?.netem?.available ? message :
          message + " · Política definida para novas sessões automáticas.");
      } else quick.setFeedback(message);
    }
  } catch (error) {
    quick.setFeedback(error.message);
  } finally {
    quickBusy = false;
    syncQuick();
  }
}

function preparedItems() {
  return (platform?.prepared ?? []).flatMap(row => {
    const media = [...catalogue.values()].find(item =>
      item.asset.media_id === row.plan.media_id && item.asset.version === row.plan.version)?.media;
    return media ? [{row,media}] : [];
  });
}

function renderPreparationContext() {
  if (quickKey !== "prepare" || $("advanced-drawer").hidden) return;
  const online = platform?.online && clientsReadFailure !== "platform";
  const wan = platform?.wan;
  const items = online ? preparedItems().filter(({row}) => !row.w2) : [];
  const ownRun = guideRun?.plan?.prepare_only && state?.id === guideRun.id ? state : null;
  const reviewed = reviewedGuide?.prepare_only;
  const observedState = ownRun ? (names[ownRun.state] ?? ownRun.state) : "";
  const active = platform?.active;
  const progress = active && active.id === ownRun?.id ? observedState : active ? "Há uma rodada ativa"
    : ownRun ? "Último preparo · " + observedState : reviewed ? "Plano revisado" : "Aguardando revisão";
  const rows = [
    ["runner", online ? "Disponível" : cfg?.experiment && !platform && !clientsReadFailure ? "Aguardando consulta" : "Indisponível"],
    ["wan", cfg?.environment !== "wan" ? "Perfil local" : !online || !wan ? "Sem confirmação" : wan.open ? "Autorizada" : "Aguardando autorização"],
    ["plan", progress],
    ["saved", !online ? "Sem confirmação" : items.length ? show(items.length) + (items.length === 1 ? " listado" : " listados") : "Nenhum listado"],
  ];
  for (const [key, label] of rows) {
    const node = $("prepare-" + key + "-state");
    if (node.textContent !== label) node.textContent = label;
  }
  $("prepare-runner-state").dataset.online = String(Boolean(online));
}

function renderPrepared(show, active) {
  const items = show && !active ? preparedItems().filter(({row})=>!row.w2) : [];
  $("quick-prepared").hidden = !items.length;
  if (!items.length) return;
  const select = $("prepared-choice");
  const signature = items.map(({row})=>row.id).join(",");
  if (signature !== preparedSignature) {
    const preferred = select.value;
    select.replaceChildren(...items.map(({row,media})=>new Option(
      media.title + " · " + row.plan.play_seconds + " s · " + row.plan.edge, row.id)));
    if (items.some(({row})=>row.id===preferred)) select.value = preferred;
    preparedSignature = signature;
    preparedQuality();
  }
  $("prepared-open").disabled = !platform?.online || actionInFlight;
}

function preparedQuality() {
  const item = preparedItems().find(({row})=>row.id === $("prepared-choice").value);
  const quality = $("prepared-quality");
  const previous = quality.value;
  quality.replaceChildren(new Option("Automática (ABR)","auto"), ...(item?.media.qualities ?? []).map(row=>
    new Option(row.profile + " fixa",row.profile)));
  if (Array.from(quality.options).some(row=>row.value===previous)) quality.value = previous;
}

function renderW2() {
  const visible = cfg?.environment === "wan";
  $("w2-lab").hidden = !visible;
  if (!visible) return;
  const assets = new Map();
  for (const {media, asset} of catalogue.values()) {
    const profiles = media.qualities?.map(row => row.profile) ?? [];
    if (["360p","480p","720p"].every(profile => profiles.includes(profile))) assets.set(asset.media_id, {media, asset});
  }
  function options(id, rows) {
    const select = $(id);
    const signature = JSON.stringify(rows);
    if (signature === select.dataset.signature) return;
    const previous = select.value;
    select.replaceChildren(...rows.map(([id,label])=>new Option(label,id)));
    if (rows.some(([id])=>id===previous)) select.value = previous;
    select.dataset.signature = signature;
  }
  options("w2-media", [...assets].map(([id,{media}])=>[id,media.title]));
  const seconds = ["H","I"].includes($("w2-condition").value) ? 120 : 72;
  const prepared = preparedItems().filter(({row})=>row.w2 && row.plan.play_seconds === seconds);
  options("w2-prepared", prepared.map(({row,media})=>[row.id,media.title + " · " + row.plan.edge + " · " + row.plan.play_seconds + " s"]));
  const batch = platform?.w2_preparation;
  const batchMatches = batch?.plan?.media_id === $("w2-media").value && batch?.plan?.edge === $("w2-edge").value &&
    batch?.plan?.version === assets.get($("w2-media").value)?.asset.version && batch?.plan?.play_seconds === seconds;
  const progress = $("w2-progress");
  progress.hidden = !batchMatches;
  if (batchMatches) {
    progress.max = batch.planned ?? Math.max(4,batch.present ?? 0);
    progress.value = batch.present ?? 0;
  }
  $("w2-progress-text").textContent = batchMatches ?
    `${batch.present ?? 0}${batch.planned ? "/" + batch.planned : ""} objetos · ${show((batch.bytes ?? 0)/1048576," MiB")} · ${batch.windows} janela(s) · ` +
    (batch.ready ? "Cache verificado" : batch.new_window && platform?.wan?.open ? "Janela disponível para continuar" : "Aguardando nova janela autorizada") :
    `${seconds} s de janela após playing e 12 s de margem em todas as variantes.`;
  const busy = !platform?.online || !!platform.active || actionInFlight;
  $("w2-budget").disabled = busy;
  $("w2-warm").disabled = busy || !assets.size || !platform?.wan?.open || (batchMatches && !batch.ready && !batch.new_window);
  $("w2-warm").textContent = batchMatches && !batch.ready ? "Continuar preparo" : `Preparar ${seconds} s`;
  $("w2-run").disabled = busy || !prepared.length || !platform?.netem?.available;
  $("w2-readiness").textContent = !platform?.online ? "Aguardando o Runner."
    : platform.active ? "Há uma execução em andamento."
    : !prepared.length ? "Nenhum recorte verificado para esta condição."
    : !platform.netem?.available ? "O host ainda não confirmou suporte ao NetEm." : "";
  const active = platform?.active;
  const w2Playback = !!active?.w2 && active.w2 !== "prepare" && !!active.browser_plan;
  $("w2-play").hidden = !w2Playback;
  $("w2-play").disabled = !w2Playback || active.state !== "running" || active.browser_reserved ||
    active.demand_remaining_s < active.browser_plan.play_seconds + active.browser_start_margin_s;
  $("w2-rate").disabled = ["A","E","G","H","I"].includes($("w2-condition").value);
}

function w2Plan(kind, asset, edge, preparedId, prepareSeconds=72) {
  const seconds = ["H","I"].includes(kind) ? 120 : kind === "prepare" ? prepareSeconds : 72;
  const concurrent = ["C","D"].includes(kind);
  const values = {asset, edge, playSeconds:seconds, duration:seconds === 120 ? 180 : 110, treatment:["E","F","I"].includes(kind) ? "fixed" : "auto",
    networkCase:["B","C","D","F"].includes(kind) ? "limited" : "stable", rate:num("w2-rate"), mib:seconds === 120 ? 128 : 64};
  const plan = guidePlan("abr", "wan", values);
  plan.browser_plan.quality = ["E","F","I"].includes(kind) ? "720p" : "auto";
  plan.w2 = kind;
  if (["G","H","I"].includes(kind)) {
    // abr-dynamic-g: mesma classe de saída, somente a taxa varia.
    plan.load.name = {G:"abr-dynamic-g2",H:"abr-dynamic-h",I:"abr-dynamic-i"}[kind];
    plan.load.global_limits.duration_s = kind === "G" ? 140 : 180;
    plan.network_plan = [[0,20,8],[20,20,1],[40,14,2.2],[54,seconds-54,8]].map(([offset_s,duration_s,rate_mbps]) => ({
      schema_version:1, link:"client-"+edge, direction:"reverse", delay_ms:0, jitter_ms:0,
      distribution:"uniform", loss_pct:0, rate_mbps, queue_packets:1000, duration_s, offset_s, seed:null
    }));
  }
  if (preparedId) plan.prepared_id = preparedId;
  else plan.prepare_only = true;
  if (concurrent) Object.assign(plan.load.global_limits, {clients:2,connections:2,rps:10});
  return plan;
}

async function submitW2(plan) {
  currentGuide = "abr";
  const id = await submit(plan);
  guideRun = {id,key:"abr",plan,values:{}};
  $("w2-feedback").textContent = plan.prepare_only ? "Preparo enviado. Acompanhe o progresso acumulado."
    : ["G","H","I"].includes(plan.w2) ? `${plan.w2}: ao habilitar Reproduzir recorte, clique imediatamente. Não troque de aba durante os ${plan.browser_plan.play_seconds} s.`
    : "Condição enviada. Quando o cache for verificado, clique em Reproduzir recorte.";
  liveGuide();
}

function initQuick() {
  const root = $("quick-controls");
  quick = globalThis.MiniCDNQuickControls.mount(root, {
    connected:true, publicDemo:cfg?.public_demo === true, originLatency:cfg?.public_origin_latency === true, onOpen(tool) {
    quickTool = tool;
    if (tool !== "cache" && $("quick-consent").contains($("lab-wan-consent"))) {
      $("lab-consent-home").append($("lab-wan-consent"));
      wanReview = false;
      showWanConsent();
    }
    quick?.setFeedback(quickHelp());
    syncQuick();
  }});
  quick.setFeedback(quickHelp());
  root.addEventListener("change", () => syncQuick());
  root.addEventListener("minicdn:quick-command", e => void quickCommand(e.detail));
  $("quick-use-edge").onclick = () => window.dispatchEvent(new Event("quick-use-edge"));
  $("advanced-back").onclick = event => {
    $("advanced-drawer").hidden = true;
    if (location.hash === "#reproducao") {
      event.preventDefault();
      $("playback-heading").focus({preventScroll:true});
      $("reproducao").scrollIntoView({block:"start"});
    }
  };
  $("prepare-class").onclick = () => { location.hash = "reproducao"; openQuick("prepare"); };
  $("advanced-nav").onclick = () => { location.hash = "reproducao"; openQuick("advanced"); };
  for (const id of ["w2-media","w2-edge","w2-condition"]) $(id).onchange = renderW2;
  $("w2-play").onclick = () => $("guide-player").click();
  $("w2-budget").onclick = () => {
    wanReview = true;
    $("laboratorio").hidden = false;
    $("lab-consent-home").append($("lab-wan-consent"));
    showWanConsent();
    $("lab-wan-consent").scrollIntoView({block:"center"});
  };
  $("w2-warm").onclick = independent(async () => {
    const asset = [...catalogue.values()].find(item=>item.asset.media_id === $("w2-media").value)?.asset;
    if (!asset) throw new Error("Selecione uma publicação adaptativa.");
    await submitW2(w2Plan("prepare", asset, $("w2-edge").value, undefined, ["H","I"].includes($("w2-condition").value) ? 120 : 72));
  }, "w2-feedback");
  $("w2-run").onclick = independent(async () => {
    const item = preparedItems().find(({row})=>row.id === $("w2-prepared").value && row.w2);
    if (!item || !$("w2-rate").reportValidity()) throw new Error("Confira o recorte e a taxa.");
    const {row} = item;
    await submitW2(w2Plan($("w2-condition").value,row.plan,row.plan.edge,row.id));
  }, "w2-feedback");
  $("prepared-choice").onchange = preparedQuality;
  $("prepared-open").onclick = independent(async () => {
    const item = preparedItems().find(({row})=>row.id === $("prepared-choice").value);
    if (!item) throw new Error("Recorte indisponível. Use Preparar aula.");
    const {row} = item;
    currentGuide = "abr";
    const values = {edge:row.plan.edge, treatment:"auto", duration:row.plan.play_seconds+30,
      playSeconds:row.plan.play_seconds, networkCase:"stable", asset:row.plan};
    const spec = guidePlan("abr", cfg.environment, values);
    spec.browser_plan.quality = $("prepared-quality").value;
    spec.prepared_id = row.id;
    $("advanced-feedback").textContent = "Revalidando os objetos locais. O play aparece após a confirmação.";
    const id = await submit(spec);
    guideRun = {id,key:"abr",values,plan:spec};
    liveGuide();
  }, "advanced-feedback");

  const slider = $("live-rate-slider"), rate = $("live-rate");
  slider.oninput = () => { rate.value = slider.value; };
  rate.oninput = () => { slider.value = rate.value || "0"; };
  paintIcons(document);
}

function text(tag, content, style) {
  const el = document.createElement(tag);
  el.textContent = content;
  if (style) el.className = style;
  return el;
}

function node(label, value) {
  const pair = document.createElement("div");
  pair.append(text("dt", label), text("dd", value));
  return pair;
}

function button(label, callback, disabled = false) {
  const el = text("button", label, "quiet");
  el.type = "button";
  el.disabled = disabled;
  el.onclick = callback;
  return el;
}

function download(data, name) {
  const url = URL.createObjectURL(data);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = name;
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function jsonFile(data, name) {
  download(new Blob([JSON.stringify(data, null, 2)], {type: "application/json"}), name);
}

async function file(run, part, name) {
  const response = await publicFetch(`/api/lab/runs/${run}/files/${part}/${name}`, {
    credentials: "omit", redirect: "error", headers: {"X-MiniCDN-Control": "1"},
    signal: AbortSignal.timeout(5000),
  });
  if (!response.ok) throw new Error("Artefato indisponível nesta execução.");
  return response.blob();
}

const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
async function wait(get, accept, seconds = 28) {
  const deadline = performance.now() + seconds * 1000;
  while (performance.now() < deadline) {
    try {
      const row = await get();
      if (accept(row)) return row;
    } catch (error) {
      if (error.name !== "TimeoutError" && error.name !== "TypeError") throw error;
    }
    await delay(300);
  }
  throw new Error("Prazo do controle esgotado. Consulte o estado antes de repetir.");
}

async function act(raw) {
  if (cfg?.public_access && !cfg.public_lab && !cfg.public_demo) throw new Error("Comandos do Runner reservados ao operador local.");
  const {receipt} = await control("/api/lab/commands", "POST", raw);
  const answer = await wait(() => control("/api/lab/receipts/" + receipt), entry => entry.status !== "pending", raw.op.startsWith("quick-") ? 55 : 28);
  if (answer.status !== "accepted") throw new Error(answer.error);
  return answer.result;
}

function limits(warm) {
  if (cfg?.environment !== "wan") return {clients:20, connections:12, rps:80};
  return warm && platform?.wan?.warm_client_limits || {clients:1, connections:1, rps:1};
}

function syncAdvancedLimits() {
  if (cfg?.environment !== "wan") return;
  const cap = limits($("lab-mode").value === "scientific" && ["D", "R"].includes($("lab-condition").value));
  for (const [name, value] of Object.entries(cap)) {
    const field = $(fields[name]);
    field.max = value;
    field.disabled = value === 1;
    if (Number(field.value) > value) field.value = value;
  }
  $("group-count").max = cap.clients;
  if (num("group-count") > cap.clients) $("group-count").value = cap.clients;
}

const guideFieldGroups = [
  ["Publicação e condição", ["assetKey", "treatment", "edge", "guideMode", "cacheCase"]],
  ["Condição de rede", ["linkScope", "routingDelay", "networkCase", "delay", "jitter", "loss", "rate"]],
  ["Demanda e limites", ["duration", "clients", "clientLimit", "directed", "objects", "concurrency", "rps", "mib", "playSeconds"]],
];

function guideField(key, label, help, options, bounds) {
  const fieldId = "guide-" + key;
  const field = document.createElement(options ? "select" : "input");
  field.id = fieldId;
  if (options) {
    field.replaceChildren(...Object.entries(options).map(([value, name]) => new Option(name, value)));
  } else {
    const [min, max, step = 1] = bounds;
    Object.assign(field, {type:"number", min, max, step, required:true});
  }
  field.value = options && !(guideValues[key] in options) ? Object.keys(options)[0] : guideValues[key] ?? field.value;
  guideValues[key] = options ? field.value : Number(field.value);
  const title = text("label", label);
  title.htmlFor = fieldId;
  const note = text("span", help);
  note.id = fieldId + "-help";
  note.setAttribute("role", "tooltip");
  field.setAttribute("aria-describedby", note.id);
  const info = button("i", () => info.focus());
  info.setAttribute("aria-label", "Ajuda sobre " + label);
  info.setAttribute("aria-describedby", note.id);
  const hint = text("span", null, "guide-help");
  hint.append(info, note);
  const line = text("div", null, "guide-label");
  line.append(title, hint);
  const wrap = text("div");
  wrap.append(line, field);
  field.addEventListener("input", () => {
    guideValues[key] = options ? field.value : field.value === "" ? NaN : Number(field.value);
    invalidateGuide();
    summarizeGuide();
    $("guide-run").disabled = true;
    showWanConsent();
  });
  if (["treatment", "networkCase", "routingDelay", "guideMode", "cacheCase"].includes(key)) field.addEventListener("change", () => { renderGuide(true); syncButtons(); });
  else field.addEventListener("change", syncButtons);
  return wrap;
}

function invalidateGuide() {
  reviewedGuide = null;
  reviewedPreparation = null;
  showWarmEstimate(null);
  wanReview = false;
  $("guide-status").textContent = "";
  $("wan-message").textContent = "";
}

function selectGuide(id, treatment) {
  if (platform?.active && currentGuide && id !== currentGuide) return;
  currentGuide = id;
  guideValues = {edge:"edge-01", concurrency:4, rps:5, mib:16, guideMode:"scientific", clientLimit:4, ...guides[id].defaults};
  if (treatment) guideValues.treatment = treatment;
  if (!("clients" in guideValues)) guideValues.clients = 1;
  invalidateGuide();
  for (const card of $("guide-cards").children) card.setAttribute("aria-pressed", String(card.dataset.guide === id));
  $("lab-advanced").open = false;
  $("guide-setup").hidden = false;
  $("lab-configuration-empty").hidden = true;
  $("lab-scenario-current").textContent = guides[id].title;
  setScenarioMenu(false);
  renderGuide(true);
  liveGuide();
  $("guide-title").focus();
}

function guideAssets() {
  const entries = [...catalogue.entries()].filter(([, row]) => currentGuide !== "abr" || row.asset.profile !== "fixed");
  if (quickKey !== "prepare") return entries;
  return [...new Map(entries.map(entry => [entry[1].asset.media_id, entry])).values()];
}

function renderGuide(fieldsChanged = false) {
  if (!currentGuide) return;
  const id = currentGuide;
  const lesson = guides[id];
  const values = guideValues;
  const assets = guideAssets();
  const preparing = quickKey === "prepare";
  const reason = unavailable(id, platform, assets, preparing);
  const prepareClip = preparing && id === "abr";
  $("guide-title").textContent = prepareClip ? "Configurar recorte" : lesson.title;
  $("guide-objective").textContent = prepareClip ? "A preparação inclui todas as variantes da publicação selecionada." : lesson.objective;
  $("guide-reading").textContent = prepareClip ? "" : lesson.question;
  $("guide-availability").textContent = reason ?? "";
  $("guide-infra").hidden = !lesson.observeOnly;
  $("guide-health").hidden = !lesson.observeOnly;
  $("guide-form").hidden = lesson.observeOnly || !!reason;
  $("guide-review").disabled = !!platform?.active || actionInFlight;
  $("guide-run").textContent = quickKey === "prepare" ? "Preparar recorte" : "Executar condição";
  const estimate = reviewedPreparation && warmEstimate(reviewedPreparation.media, reviewedGuide.browser_plan.play_seconds,
    reviewedPreparation.budget, platform?.wan);
  if (estimate) {
    showWarmEstimate(estimate, reviewedPreparation.budget);
    const status = $("guide-status");
    if (!platform?.active && estimate.blockers.length) status.textContent = "Execução bloqueada. " + estimate.blockers.join(" ");
    else if (status.textContent.startsWith("Execução bloqueada.")) status.textContent = "Plano revisado. Confira a estimativa e prepare o recorte.";
  }
  $("guide-run").disabled = !!estimate?.blockers.length || !reviewedGuide || !!platform?.active || actionInFlight ||
    cfg?.environment === "wan" && !platform?.wan?.open || !!reason;
  if (lesson.observeOnly || reason) return;

  const cap = limits(lesson.warm || id === "cache" && values.treatment === "D");
  const signature = JSON.stringify([id, preparing, values.treatment, values.guideMode, values.cacheCase, cap, assets.map(([key]) => key)]);
  if (fieldsChanged || signature !== guideSignature) {
    guideSignature = signature;
    for (const [name, max] of Object.entries(cap)) values[name === "connections" ? "concurrency" : name] = Math.min(
      values[name === "connections" ? "concurrency" : name], max);
    const sections = guideFieldGroups.map(([title]) => {
      const section = text("fieldset", null, "lab-guide-block");
      section.append(text("legend", title));
      return section;
    });
    const show = (key, ...args) => {
      const group = guideFieldGroups.findIndex(([, keys]) => keys.includes(key));
      sections[group].append(guideField(key, ...args));
    };
    show("assetKey", preparing ? "Publicação adaptativa" : id === "abr" ? "Publicação e qualidade fixa de referência" : "Mídia e representação",
      id === "abr" ? "Na condição automática, a mesma publicação será reproduzida em ABR." : "O gerador mantém esta representação em toda a demanda.",
      Object.fromEntries(assets.map(([key, item]) => [key,preparing ? item.media.title : item.label])));
    if (!preparing) show("treatment", id === "routing" ? "Política" : "Condição", "Mantenha os demais parâmetros ao trocar esta condição.", lesson.treatments);
    if (id !== "routing" && !(id === "cache" && values.treatment === "A")) {
      show("edge","Edge","Este Edge recebe o tráfego e define o enlace local do tratamento.", {"edge-01":"Edge 01","edge-02":"Edge 02"});
    }
    const draft = guidePlan(id, cfg.environment, values);
    if (["A","B","C"].includes(draft.condition) && id !== "abr") {
      show("guideMode","Modo da rodada","Exploratório permite intervenções. O modo científico usa o plano congelado.",
        {scientific:"Científico",exploratory:"Exploratório"});
      if (values.guideMode === "exploratory" && cfg.environment === "local") {
        show("clientLimit","Teto de consumidores","Reserve capacidade para adicionar consumidores na demanda.",null,[1,cap.clients]);
      }
    }
    if (!preparing) show("duration","Duração da demanda (s)", "Tempo de coleta após a preparação. Em ABR, reserve tempo para abrir o player.", null, [id === "abr" ? 30 : 8,120]);
    if (id !== "abr") {
      show("clients","Clientes virtuais", "Cada consumidor faz requisições HTTP na mesma rodada.", null, [id === "routing" ? 2 : 1, cap.clients]);
      if (id === "routing") show("directed","Clientes dirigidos ao Edge 01",
        "Os demais clientes consultam a política automática. Preserve ao menos um cliente automático.", null, [1,cap.clients-1]);
      show("objects","Objetos por cliente","Inclui playlists. Use poucos objetos para uma demonstração curta.",null,[3,12]);
      show("concurrency","Conexões do gerador","Limite operacional de conexões locais. A cota HTTPS à VPS é independente.",null,[1,cap.connections]);
      show("rps","Requisições/s locais","Proteção do gerador. Este valor não é uma condição de rede simulada.",null,[1,cap.rps]);
      show("mib","Orçamento do gerador (MiB)","Teto de bytes recebidos pelo gerador na demanda. A janela WAN tem orçamento próprio.",null,[1,128]);
    }
    if (id === "latency") show("linkScope","Trecho do atraso",
      "Cliente–Edge afeta inclusive HITs. Edge–Origin atua na perna local até o gateway na WAN e aparece nas buscas à origem.",
      {access:"Cliente–Edge",upstream:"Edge–Origin"});
    if (id === "latency") show("cacheCase","Estado inicial do cache",
      "Repita com HITs para ver quais trechos continuam sendo percorridos.",
      {C:"Cache frio",D:"Cache aquecido"});
    if (id === "routing") show("routingDelay","Atraso de acesso",
      "As políticas tomam decisões com as medições reais de cada caminho.",{0:"Sem atraso",1:"Atrasar Edge 01",2:"Atrasar Edge 02"});
    if (id === "abr") {
      if (!preparing) show("networkCase","Condição da rede","Aplique o mesmo limite a ABR e à qualidade fixa para comparar adaptação.",
        {stable:"Rede estável",limited:"Banda limitada"});
      show("playSeconds","Recorte de reprodução (s)","O Edge prepara o recorte e a margem de buffer para todas as variantes.",null,[8,24]);
    }
    if (id === "latency" && values.treatment === "delay" || id === "impairments" ||
        id === "routing" && Number(values.routingDelay) > 0) {
      show("delay","Atraso adicional por sentido (ms)","Com 25 ms em cada sentido, o acréscimo nominal de ida e volta é 50 ms.",null,[1,300]);
    }
    if (id === "impairments" && values.treatment === "jitter") {
      show("jitter","Jitter (ms)","Variação do atraso por pacote. Este roteiro usa distribuição normal. Por exemplo, 25 ms de atraso e 10 ms de jitter não fixam a faixa em 15–35 ms.",null,[1,100]);
    }
    if (id === "impairments" && values.treatment === "loss") {
      show("loss","Perda de pacotes (%)","Percentual nominal aplicado pelo kernel. Meça os drops e os efeitos no HTTP.",null,[0.1,10,0.1]);
    }
    if (id === "abr" && values.networkCase === "limited" || id === "bandwidth" && values.treatment === "rate") {
      show("rate","Banda agregada (Mb/s)","Teto agregado no sentido Edge → clientes. Vários consumidores compartilham o enlace.",null,[1,100]);
    }
    $("guide-fields").replaceChildren(...sections.filter(section => section.childElementCount > 1));
  }
  summarizeGuide();
}

function currentGuidePlan() {
  const values = guideValues;
  const asset = catalogue.get(values.assetKey)?.asset;
  if (!asset || !$("guide-form").checkValidity()) throw new Error("Confira os campos do plano.");
  if (currentGuide === "routing" && values.directed >= values.clients) {
    throw new Error("Reserve pelo menos um cliente para a política automática.");
  }
  const plan = guidePlan(currentGuide, cfg.environment, {...values, asset});
  if (quickKey === "prepare" && plan.browser_plan) {
    plan.prepare_only = true;
    plan.browser_plan.quality = "auto";
    plan.load.global_limits.duration_s = plan.browser_plan.play_seconds + 8;
    plan.network_plan = [];
  }
  if (!plan.browser && plan.mode === "exploratory" && cfg.environment === "local" && values.clientLimit < values.clients) {
    throw new Error("O teto de consumidores precisa cobrir o grupo inicial.");
  }
  if (currentGuide === "impairments" && values.treatment === "jitter" && values.jitter > values.delay) {
    throw new Error("O jitter não pode superar o atraso base.");
  }
  return plan;
}

function summarizeGuide() {
  const v = guideValues, g = guides[currentGuide];
  const plan = guidePlan(currentGuide, cfg.environment, {...v, asset:null});
  const route = currentGuide === "routing" ? `${v.directed} dirigidos ao Edge 01 · ${v.clients-v.directed} automáticos`
    : plan.condition === "A" ? "Origin direto" : v.edge === "edge-01" ? "Edge 01" : "Edge 02";
  if (quickKey === "prepare") {
    $("guide-summary").textContent = route + " · recorte de " + show(v.playSeconds," s") + " · todas as variantes";
    return;
  }
  $("guide-summary").textContent = `${g.treatments[v.treatment]} · ${route} · ${show(v.duration," s")} · ` +
    (plan.browser ? `player real por ${show(v.playSeconds," s")} · cache verificado` : `${show(v.clients)} cliente(s) · ${show(v.objects)} objetos/cliente`) +
    (currentGuide === "latency" ? v.cacheCase === "D" ? " · cache aquecido" : " · cache frio" : "") +
    " · " + (plan.network_plan[0] ? profileName(plan.network_plan[0]) : "rede sem degradação artificial");
}

function showWanConsent() {
  const budget = platform?.wan;
  $("lab-wan-consent").hidden = !wanReview || cfg?.environment !== "wan" || !budget;
  $("wan-open").disabled = !platform?.online || !!platform?.active ||
    (budget?.deadline ?? 0) > Date.now()/1000 || actionInFlight;
  if (!budget || $("lab-wan-consent").hidden) return;
  const attempts = Math.max(0, budget.attempt_limit - budget.attempts);
  const bytes = Math.max(0, budget.byte_limit - budget.bytes);
  const cooldown = !budget.open && budget.deadline > Date.now()/1000
    ? " A janela anterior termina às " + new Date(budget.deadline*1000).toLocaleTimeString("pt-BR") + "." : "";
  const restriction = "Uma conexão à VPS, intervalo mínimo de 2 s e zero retries. Catálogo de preparo, aquecimento e MISS compartilham a cota.";
  const limits = budget.max_limits;
  const defaults = budget.default_limits;
  $("wan-limits").hidden = budget.open || !limits;
  if (limits && defaults) {
    for (const [id,key,scale] of [["wan-attempts","attempts",1],["wan-mib","mib",1],["wan-minutes","seconds",60]]) {
      const input = $(id);
      input.max = limits[key]/scale;
      if (!input.value) input.value = defaults[key]/scale;
    }
    $("wan-limits-caption").textContent = `Tetos da plataforma · ${limits.attempts} tentativas · ${limits.mib} MiB · ${limits.seconds/60} min.`;
  }
  $("wan-budget").textContent = (budget.open ? `Janela aberta · saldo de ${attempts} tentativas e ${show(bytes/1048576," MiB")}. `
    : "Configure o orçamento para esta janela. ") +
    restriction + cooldown + " Os controles de carga local são separados da emulação de rede.";
}

function nextCondition() {
  const treatments = Object.keys(guides[currentGuide].treatments);
  const next = treatments[treatments.indexOf(guideValues.treatment)+1];
  if (next) {
    guideValues.treatment = next;
    invalidateGuide();
    renderGuide(true);
    syncButtons();
    $("guide-title").focus();
  }
}

function liveGuide() {
  $("lab-execution-empty").hidden = Boolean(state) || !platform?.online;
  const lesson = /^guia-([^-]+)-/.exec(state?.name ?? "")?.[1];
  const run = lesson === currentGuide || !currentGuide ? state : null;
  const player = platform?.active?.browser_plan ?? guideRun?.plan?.browser_plan;
  showStages(run, platform?.wan);
  observeLive({lesson:currentGuide ?? lesson, run,
    view:currentGuide === "availability" || lesson === "routing" && run ? controllerView : null,
    edge:run && lesson === "abr" && player?.edge, environment:cfg?.environment, wan:platform?.wan});
  liveControls(run);
  for (const card of $("guide-cards").querySelectorAll("button")) {
    card.disabled = !!platform?.active && !!currentGuide && card.dataset.guide !== currentGuide;
  }
  $("guide-results").hidden = !run || !finish.has(run.state);
  $("live-phases").hidden = !run;
  const active = platform?.active;
  $("guide-player").hidden = active?.state !== "running" || !active.browser_plan;
  const tooLate = active?.demand_remaining_s != null &&
    active.demand_remaining_s < (active.browser_plan?.play_seconds ?? 0) + (active.browser_start_margin_s ?? 5);
  $("guide-player").disabled = cfg?.environment === "wan" && Boolean(active?.browser_reserved || tooLate);
  $("guide-player").title = active?.browser_reserved ? "Esta rodada já recebeu um Play." :
    tooLate ? "Tempo insuficiente para iniciar o recorte." : "";
  syncQuick();
  const treatments = Object.keys(guides[currentGuide]?.treatments ?? {});
  $("guide-next").hidden = state?.id !== guideRun?.id || state?.state !== "completed" ||
    currentGuide !== guideRun?.key || guideValues.treatment !== guideRun?.values.treatment ||
    !treatments[treatments.indexOf(guideValues.treatment)+1];
}

function liveControls(run) {
  if (pendingNetwork && (!run || run.id !== pendingNetwork.id || finish.has(run.state))) {
    pendingNetwork = null;
    $("live-network-feedback").textContent = "A execução terminou. Consulte a restauração registrada.";
  }
  const active = run && platform?.active?.id === run.id && run.state === "running" && run.mode === "exploratory";
  const player = platform?.active?.browser_plan;
  const editable = active && !platform?.active?.w2 && platform?.netem?.available && run.demand_epoch;
  const form = $("live-network-form");
  form.hidden = !editable;
  for (const field of form.querySelectorAll("input,select")) field.disabled = !editable;
  $("live-groups").hidden = !active || cfg.environment !== "local" || !run.live?.groups;
  const playing = typeof player?.edge === "string";
  for (const name of ["link","delay","jitter","loss"]) {
    $("live-" + name + "-field").hidden = playing;
  }
  if (editable && editedNetworkRun !== run.id) {
    editedNetworkRun = run.id;
    const value = run.network?.applied;
    $("live-link").value = playing ? "client-" + player.edge : value?.link ?? "client-" + (guideRun?.values?.edge ?? "edge-01");
    for (const [name,key] of [["delay","delay_ms"],["jitter","jitter_ms"],["loss","loss_pct"],["rate","rate_mbps"]]) {
      $("live-" + name).value = value?.[key] ?? (name === "rate" ? "" : 0);
    }
    $("live-rate-slider").value = $("live-rate").value || "0";
    $("live-network-feedback").textContent = "";
  }
  const network = run?.network;
  const confirmed = !platform?.netem?.available ? "NetEm indisponível neste ambiente" : network?.state === "verified" ? "Confirmado no kernel · " + profileName(network.applied)
    : network?.state === "applying" ? "Aplicando no kernel"
    : network?.state === "restoring" ? "Restaurando baseline" : "Baseline";
  $("live-network-status").textContent = playing ? "Entrega " + player.edge + " → navegador · " + confirmed : confirmed;
  if (pendingNetwork && pendingNetwork.id === run?.id && run.network?.confirmed_utc && run.network.confirmed_utc !== pendingNetwork.previous) {
    if (pendingNetwork.reset && run.network.state === "baseline" || !pendingNetwork.reset && run.network.state === "verified") {
      $("live-network-feedback").textContent = pendingNetwork.reset ? "Baseline confirmado pelo executor." : "Perfil confirmado no kernel.";
      pendingNetwork = null;
    }
  }
  $("live-apply").disabled = $("live-reset").disabled = !editable || actionInFlight || !!pendingNetwork;
  if ($("live-groups").hidden) return;
  const send = (group, count) => independent(async () => {
    await act({op:"resize", run_id:run.id, group, count});
    $("live-group-feedback").textContent = "Grupo " + group + " atualizado pelo gerador.";
  }, "live-group-feedback")();
  const target = $("live-group-rows");
  const groups = Object.entries(run.live.groups);
  const loaded = groups.reduce((sum, [,g]) => sum+g.configured,0);
  const signature = JSON.stringify([run.id, actionInFlight, groups.map(([id,g])=>[id,g.configured,g.active,g.stopped])]);
  if (target.dataset.signature === signature) return;
  target.dataset.signature = signature;
  target.replaceChildren(...groups.map(([name,g]) => {
    const row = text("div", null, "live-group-line");
    const less = button("−", () => send(name, g.configured-1), actionInFlight || g.configured === 0 || g.stopped);
    const more = button("+", () => send(name, g.configured+1), actionInFlight || loaded >= run.budget.clients || g.stopped);
    less.setAttribute("aria-label", "Remover consumidor de " + name);
    more.setAttribute("aria-label", "Adicionar consumidor a " + name);
    row.append(text("strong", name + " · " + g.active + " ativos / " + g.configured + " configurados"), less, more);
    return row;
  }));
}

async function liveNetwork(reset) {
  const run = state;
  if (!run || platform?.active?.id !== run.id || run.mode !== "exploratory" || run.state !== "running") return;
  const remaining = platform.active.demand_remaining_s ??
    run.budget.demand_seconds - (Date.now() - Date.parse(run.demand_epoch.utc))/1000;
  const player = platform.active.browser_plan;
  if (reset && run.network?.state === "baseline") {
    $("live-network-feedback").textContent = "O executor já verificou o baseline.";
    return;
  }
  if (!reset && remaining < 5) throw new Error("Restam menos de cinco segundos de demanda.");
  const delay = player ? 0 : num("live-delay");
  const jitter = player ? 0 : num("live-jitter");
  const loss = player ? 0 : num("live-loss");
  const rate = nullableNumber("live-rate") || null;
  if (!reset && !(delay || jitter || loss || rate)) throw new Error("Use Restaurar baseline para retirar a degradação.");
  const result = await act({op:reset ? "network-reset" : "network-apply", run_id:run.id, ...(!reset && {
    payload:{schema_version:1, link:player ? "client-" + player.edge : $("live-link").value,
      direction:player || rate ? "reverse" : "both", delay_ms:delay, jitter_ms:jitter, loss_pct:loss,
      distribution:jitter ? "normal" : "uniform", rate_mbps:rate, queue_packets:1000,
      duration_s:Math.floor(remaining)-2, offset_s:0, seed:null}
  })});
  if (result.queued) {
    pendingNetwork = {id:run.id, reset, previous:run.network?.confirmed_utc};
    $("live-network-feedback").textContent = "Pedido aceito. Aguardando confirmação do executor.";
  }
}

$("live-network-form").onsubmit = event => {
  event.preventDefault();
  void independent(() => liveNetwork(false), "live-network-feedback")();
};
$("live-reset").onclick = independent(() => liveNetwork(true), "live-network-feedback");

function syncButtons() {
  const available = cfg?.experiment && platform?.online && !actionInFlight;
  const active = platform?.active;
  const wan = cfg?.environment === "wan";
  syncAdvancedLimits();
  showWanConsent();
  renderGuide();
  const editing = !active?.w2 && active?.state === "running" && active?.mode === "exploratory";
  $("add-group").textContent = editing ? "Adicionar à execução" : "Adicionar ao plano";
  $("add-group").disabled = !available || (Boolean(active) && !editing);
  const cannotRun = !available || Boolean(active) || (wan && !platform?.wan?.open);
  $("lab-start").disabled = cannotRun;
  $("start-explore").disabled = cannotRun || ["D","R"].includes($("lab-condition").value);
  $("lab-validate").disabled = !available || Boolean(active);
  for (const id of ["cancel-run", "lab-cancel"]) $(id).disabled = !available || !active || active.state === "stopping";
  $("cancel-run").disabled ||= clientsReadFailure === "platform";
  renderClients();
  renderInfraRunner(platform, cfg, clientsReadFailure === "platform");
  renderPreparationContext();
  for (const id of ["lab-export", "lab-import"]) $(id).disabled = !cfg?.experiment || Boolean(active);
  const netem = available && platform?.netem?.available;
  const manual = netem && editing && Boolean(state?.demand_epoch);
  $("network-editor").disabled = !netem || (Boolean(active) && !manual);
  $("network-seed-wrap").hidden = !platform?.netem?.seed_supported;
  $("network-add").disabled = !netem || Boolean(active);
  $("network-apply").disabled = !manual;
  $("network-reset").disabled = !manual;
  for (const remove of $("network-plan").querySelectorAll("button")) remove.disabled = Boolean(active);
  const network = state?.network;
  $("network-status").textContent = network
    ? ({baseline: "Baseline verificado", applying: "Aplicando", verified: "Confirmado no kernel",
        restoring: "Restaurando baseline"}[network.state] ?? network.state) +
        (network.applied || network.desired ? " · " + profileName(network.applied ?? network.desired) : "") +
        (network.confirmed_utc ? " · " + network.confirmed_utc : "")
    : netem ? "Baseline · capacidade NetEm verificada neste host"
      : "Emulação indisponível. Inicie o Runner local com --netem.";
  for (const id of ["stream-network", "infra-network"]) {
    $(id).hidden = !active;
    $(id).textContent = active ? "Ensaio " + active.id.slice(0,8) + " · " +
      (platform?.netem?.available ? $("network-status").textContent : "baseline") : "";
  }
}

function labelEnvironment() {
  const info = $("environment");
  if (!cfg) return;
  const runner = $("lab-runner-state");
  const runnerState = !cfg.experiment ? "disabled" : !platform ? "checking" : platform.online ? "online" : "offline";
  runner.dataset.state = runnerState;
  runner.textContent = {disabled:"Runner desabilitado", checking:"Consultando Runner",
    online:"Runner disponível", offline:"Runner indisponível"}[runnerState];
  if (!cfg.controller) {
    info.textContent = "Uso normal · catálogo " + cfg.catalog_origin + " · políticas e carga local indisponíveis";
    return;
  }
  if (!cfg.experiment) {
    info.textContent = "Laboratório local do Controller · upstream http://origin · Runner desabilitado";
    return;
  }
  const age = platform?.updated_utc ? Math.round((Date.now() - Date.parse(platform.updated_utc)) / 1000) : null;
  const cache = Object.entries(platform?.cache_modes ?? {}).map(([edge, mode]) => edge + " " + mode).join(" · ");
  const services = platform?.inventory?.services ? Object.keys(platform.inventory.services).length : null;
  const wan = cfg.environment === "wan";
  const budget = platform?.wan;
  const windowText = wan && budget && platform?.wan_experiment ? " · janela experimental " + (budget.open ? "aberta" : "fechada") +
    " · " + budget.attempts + "/" + budget.attempt_limit + " tentativas" : "";
  info.textContent = (wan ? (platform?.wan_experiment ? "Experimento WAN com orçamento · " : "Uso normal · HTTPS direto · ") : "Laboratório isolado · upstream ") + (platform?.upstream ?? "aguardando") + windowText +
    " · Runner " + (platform?.online ? "online" : "indisponível") +
    (services ? " · " + services + " serviços verificados" : "") + (cache ? " · " + cache : "") +
    (age != null ? " · amostra " + age + " s atrás" : "");
}

export function initLab(config) {
  cfg = config;
  const toggle = $("lab-scenario-toggle");
  toggle.onclick = () => setScenarioMenu(toggle.getAttribute("aria-expanded") !== "true");
  $("laboratorio").addEventListener("keydown", event => {
    if (event.key !== "Escape" || !toggle.getClientRects().length || toggle.getAttribute("aria-expanded") !== "true") return;
    event.preventDefault();
    setScenarioMenu(false);
    toggle.focus();
  });
  $("lab-execution-link").onclick = () => {
    $("lab-execution-title").focus({preventScroll:true});
    $("lab-execution").scrollIntoView({block:"start"});
  };
  const icons = {cache:"database", latency:"timer", bandwidth:"gauge", impairments:"activity",
    abr:"video", routing:"network", availability:"shield"};
  $("guide-cards").replaceChildren(...Object.entries(guides).map(([key, lesson]) => {
    const card = button("", () => selectGuide(key));
    card.className = "guide-card";
    card.dataset.guide = key;
    card.title = lesson.objective;
    card.setAttribute("aria-pressed","false");
    const icon = text("span", null, "guide-icon");
    icon.dataset.icon = icons[key];
    icon.setAttribute("aria-hidden","true");
    card.append(icon, text("strong", lesson.title), text("span", lesson.subtitle));
    return card;
  }));
  const advanced = button("", () => {
    currentGuide = null;
    invalidateGuide();
    $("guide-setup").hidden = true;
    $("lab-configuration-empty").hidden = true;
    $("lab-scenario-current").textContent = "Personalizado";
    setScenarioMenu(false);
    $("lab-advanced").open = true;
    for (const card of $("guide-cards").querySelectorAll("[aria-pressed]")) card.setAttribute("aria-pressed","false");
    advanced.setAttribute("aria-pressed","true");
    $("lab-advanced").querySelector("summary").focus();
    liveGuide();
    syncButtons();
  });
  advanced.className = "guide-card";
  advanced.setAttribute("aria-pressed","false");
  const advancedIcon = text("span",null,"guide-icon");
  advancedIcon.dataset.icon = "settings";
  advancedIcon.setAttribute("aria-hidden","true");
  advanced.append(advancedIcon, text("strong","Personalizado"), text("span","Configuração avançada"));
  $("guide-cards").append(advanced);
  initQuick();
  labelEnvironment();
  syncButtons();
  renderNetworkPlan();
  $("group-policy").replaceChildren(...Object.entries(policies).filter(([key]) => key !== "manual")
    .map(([key, label]) => new Option(label, key)));
  if (config.environment === "wan") {
    $("lab-repetitions").value = 1;
    $("lab-repetitions").disabled = true;
    for (const key of ["clients","connections","rps"]) {
      $(fields[key]).value = 1;
      $(fields[key]).disabled = true;
    }
    $("group-max").value = 3;
    $("group-work").value = "paced";
    $("group-work").querySelector('[value="saturation"]').disabled = true;
    for (const id of ["client-origin", "edge-01-origin", "edge-02-origin"]) {
      const option = $("network-link").querySelector(`[value="${id}"]`);
      option.textContent = linkNames[id] + " · perna local até o gateway";
    }
  }
  if (config.experiment) void refreshLab();
  else {
    $("lab-status").textContent = "Inicie o Experiment Runner para usar este painel.";
    renderClients();
    renderInfraRunner(platform, cfg, false);
  }
}

export function setLabCatalogue(items) {
  const selected = new Set([...$("group-assets").selectedOptions].map(option => option.value));
  catalogue = new Map();
  for (const item of items) {
    const version = mediaPath(item.manifest_path).version;
    const profiles = item.stream_type === "fixed" ? ["fixed"] : item.qualities.map(q => q.profile);
    for (const profile of profiles) {
      const key = item.id + "-" + version + "-" + profile;
      catalogue.set(key, {asset: {media_id: item.id, version, profile},
        media:item, label: item.title + " · " + version.slice(-6) + " · " + (profile === "fixed" ? "Fixa" : profile)});
    }
  }
  $("group-assets").replaceChildren(...[...catalogue].map(([key, entry]) =>
    new Option(entry.label, key, false, selected.has(key))));
  renderGuide();
  syncQuick();
}

function group() {
  const out = {id: $("group-id").value.trim(), clients: num("group-count"), destination: $("group-dest").value,
    policy: $("group-policy").value, workload: $("group-work").value, arrival: $("group-arrival").value,
    spread_s: num("group-spread"), duration_s: num("group-duration"), max_requests: num("group-max"),
    interval_s: num("group-interval"), assets: [...$("group-assets").selectedOptions].map(option => catalogue.get(option.value).asset)};
  if (!/^[a-z0-9][a-z0-9-]{0,39}$/.test(out.id) || !out.assets.length) throw new Error("Informe ID e selecione mídia.");
  if (out.assets.length > 1 && out.workload !== "mixed") throw new Error("Selecione uma mídia para este workload.");
  return out;
}

function scenario() {
  const mode = $("lab-mode").value;
  const wan = cfg?.environment === "wan";
  return {...imported, schema_version: 2, environment: wan ? "wan" : "local", mode, condition: $("lab-condition").value,
    network_plan: plannedNetwork,
    repetitions: wan ? 1 : num("lab-repetitions"), browser: mode === "exploratory" && $("lab-browser").checked,
    load: {...imported?.load, schema_version: 1, name: imported?.load?.name ?? "portal-local",
      seed: num("lab-seed"), ...(wan ? {timeout_s:10} : {}), mode: mode === "scientific" ? "frozen" : "exploratory",
      global_limits: Object.fromEntries(Object.entries(fields).map(([key, id]) => [key, num(id)])),
      groups: draft, ...(wan ? {retries: 0} : {})}};
}

const linkNames = {"client-edge-01": "Cliente–Edge 01", "client-edge-02": "Cliente–Edge 02",
  "client-origin": "Cliente–Origin", "edge-01-origin": "Edge 01–Origin", "edge-02-origin": "Edge 02–Origin"};
const directions = {forward: "ida", reverse: "volta", both: "ida e volta"};
const nullableNumber = id => $(id).value === "" ? null : num(id);

function networkProfile() {
  return {schema_version: 1, link: $("network-link").value, direction: $("network-direction").value,
    delay_ms: num("network-delay"), jitter_ms: num("network-jitter"),
    distribution: $("network-distribution").value, loss_pct: num("network-loss"),
    rate_mbps: nullableNumber("network-rate"), queue_packets: num("network-queue"),
    offset_s: num("network-offset"), duration_s: num("network-duration"),
    seed: platform?.netem?.seed_supported ? nullableNumber("network-seed") : null};
}

function profileName(p) {
  const values = [];
  if (p.delay_ms) values.push(show(p.delay_ms, " ms/sentido"));
  if (p.jitter_ms) values.push("jitter " + show(p.jitter_ms, " ms"));
  if (p.loss_pct) values.push("perda " + show(p.loss_pct, "%"));
  if (p.rate_mbps) values.push(show(p.rate_mbps, " Mb/s agregados"));
  return (linkNames[p.link] ?? p.link) + " · " + directions[p.direction] + " · " + (values.join(", ") || "baseline");
}

function updateNominal() {
  const p = networkProfile();
  $("network-nominal").textContent = "RTT adicional nominal " + show(p.delay_ms * (p.direction === "both" ? 2 : 1), " ms") +
    ". A banda é compartilhada por fila de saída. Na ida, navegador e gerador têm filas distintas.";
}

function renderNetworkPlan() {
  $("network-plan").replaceChildren(...plannedNetwork.map((p, index) => {
    const row = text("li", "+" + show(p.offset_s, " s · ") + profileName(p) + " · " + show(p.duration_s, " s "));
    row.append(button("Remover", () => { plannedNetwork.splice(index, 1); renderNetworkPlan(); }, Boolean(platform?.active)));
    return row;
  }));
  updateNominal();
}

$("network-editor").addEventListener("input", updateNominal);
$("network-preset").onchange = () => {
  const choice = $("network-preset").value;
  if (!choice) return;
  const preset = {baseline: {}, delay: {delay: 25}, rate: {rate: 2, direction: "reverse"},
    jitter: {delay: 40, jitter: 10, distribution: "normal"}, loss: {loss: 1, direction: "forward"}}[choice];
  for (const [key, fallback] of Object.entries({delay: 0, jitter: 0, loss: 0, rate: "",
    direction: "both", distribution: "uniform", seed: ""})) $("network-" + key).value = preset[key] ?? fallback;
  updateNominal();
};

$("network-add").onclick = independent(async () => {
  const profile = networkProfile();
  const old = plannedNetwork;
  plannedNetwork = [...old, profile].sort((a,b) => a.offset_s - b.offset_s);
  try {
    await control("/api/lab/scenario", "POST", scenario());
    renderNetworkPlan();
    $("lab-status").textContent = "Evento programado no plano.";
  } catch (error) {
    plannedNetwork = old;
    throw error;
  }
});
for (const action of ["apply", "reset"]) $("network-" + action).onclick = independent(async () => {
  const command = {op: "network-" + action, run_id: platform.active.id};
  if (action === "apply") command.payload = {...networkProfile(), offset_s: 0};
  await act(command);
  $("lab-status").textContent = "Intervenção enfileirada. Confira o estado da verificação.";
});


function independent(fn, target = "lab-status") {
  return async () => {
    if (actionInFlight) return;
    actionInFlight = true;
    syncButtons();
    try { await fn(); }
    catch (error) { $(target).textContent = error.message; }
    finally { actionInFlight = false; syncButtons(); }
  };
}

async function submit(plan = scenario()) {
  if (cfg?.environment === "wan" && !window.dispatchEvent(new Event("wan-before-submit", {cancelable: true}))) {
    throw new Error("Encerre a reprodução antes de executar o experimento WAN.");
  }
  const validated = await control("/api/lab/scenario", "POST", plan);
  const action = await act({op: "submit", scenario: validated.scenario});
  $("lab-status").textContent = "Execução enviada · " + action.id;
  await refreshLab();
  return action.id;
}

const clients = createClientsView($("clientes"), {
  names,
  remove: removeDraftGroup,
  command: payload => independent(async () => {
    $("clients-inspector-feedback").textContent = "Aguardando o recibo do Runner…";
    await act(payload);
    $("clients-inspector-feedback").textContent = payload.op === "resize"
      ? "Alteração aceita pelo Runner." : "Encerramento aceito pelo Runner.";
  }, "clients-inspector-feedback")(),
});

function renderClients() {
  clients.render({draft, platform, session:state, enabled:cfg?.experiment, pending:actionInFlight,
    failed:clientsReadFailure, wan:cfg?.environment === "wan"});
}

function removeDraftGroup(id) {
  if (platform?.active || actionInFlight) return;
  draft = draft.filter(group => group.id !== id);
  groups();
  renderClients();
}

function groups() {
  const active = platform?.active;
  const planned = row => {
    const card = text("div", row.id, "lab-row");
    card.append(text("p", row.clients + " · " + row.destination + " · " + row.workload));
    card.append(button("Remover do plano", () => removeDraftGroup(row.id), !!active));
    return card;
  };
  $("advanced-group-list").replaceChildren(...draft.map(planned));
}

function timeline(found) {
  $("lab-status").textContent = found ? names[found.state] + " · " + found.id +
    (found.reason ? " · " + found.reason : "") : "Runner local disponível.";
  const budget = found?.budget;
  if (budget) $("lab-summary").replaceChildren(node("Rodada e condição", (found.round ?? 0) + " · " + found.condition),
    node("Teto de tentativas", show(budget.request_attempts)), node("Teto de bytes", show(budget.bytes, " B")),
    node("Tempo de demanda", show(budget.demand_seconds, " s")));
  return found ? file(found.id, "run", "events.json").then(blob => blob.text()).then(JSON.parse).then(events => {
    $("lab-timeline").replaceChildren(...events.slice(-20).reverse().map(row =>
      text("li", row.utc + " · " + (row.state ? names[row.state] : row.event) +
        (row.profile ? " · " + profileName(row.profile) : "") + (row.detail ? " · " + row.detail : ""))));
  }).catch(() => {}) : Promise.resolve();
}

function publishActivity() {
  const quick = platform.quick;
  const virtual = (report) => (report?.activity ?? []).map(row => ({
    ...row, type:row.action, utc:row.decision_utc ?? row.timestamp_utc,
  }));
  const notify = (id, events) => {
    if (events.length) window.dispatchEvent(new CustomEvent("lab-activity", {detail:{id, events}}));
  };
  notify(null, [...(quick?.network_events ?? []), ...virtual(quick?.last_clients), ...virtual(quick?.clients)]);
  if (state) notify(state.id, [...(state.network_events ?? []), ...virtual(state.live)]);
}

async function refreshLab() {
  if (!cfg?.experiment || refreshInFlight || (document.hidden && !state?.browser_allowed)) return;
  refreshInFlight = true;
  try {
    let reading = "platform";
    let ended;
    try {
      platform = await control("/api/lab");
      reading = "round";
      ended = state?.browser_allowed && state.state === "running" &&
          (!platform.active || platform.active.id !== state.id || platform.active.state !== "running") ? state.id : null;
      if (platform.active) state = await control("/api/lab/runs/" + platform.active.id);
      else if (state && !finish.has(state.state)) state = await control("/api/lab/runs/" + state.id);
      clientsReadFailure = null;
    } catch (error) {
      clientsReadFailure = reading;
      throw error;
    }
    publishActivity();
    if (ended) window.dispatchEvent(new CustomEvent("lab-playback-ended", {detail: ended}));
    labelEnvironment();
    if (platform.updated_utc !== lastPanelAge && state && !$("laboratorio").hidden) {
      lastPanelAge = platform.updated_utc;
      await timeline(state);
    }
    groups();
    if (currentGuide === "routing" && !$("laboratorio").hidden && platform.online) {
      controllerView = await control("/api/edges").catch(() => null);
    }
    if (currentGuide === "availability" && !$("laboratorio").hidden && platform.online) {
      const health = controllerView = await control("/api/edges").catch(() => null);
      const labels = {up:"Disponível", down:"Indisponível", unknown:"Sem amostra"};
      const rows = (health?.edges ?? []).map(edge => node(edge.edge_id,
        "Processo " + labels[edge.process.state] + " · entrega " + labels[edge.delivery.state]));
      if (!rows.length) rows.push(node("Controller", "Sem medição disponível"));
      const move = health?.decisions?.findLast(row => row.previous_edge && row.edge_id);
      if (move) rows.push(node("Última reatribuição observada", move.previous_edge + " → " + move.edge_id));
      $("guide-health").replaceChildren(...rows);
    }
    liveGuide();
    if (!$("resultados").hidden) await refreshHistory();
  } catch {
    $("lab-status").textContent = "Observação do Runner indisponível.";
    $("lab-runner-state").dataset.state = "offline";
    $("lab-runner-state").textContent = "Runner sem observação";
    $("lab-execution-empty").hidden = true;
  } finally {
    refreshInFlight = false;
    syncButtons();
  }
}

async function refreshHistory() {
  const response = await control("/api/lab/runs").catch(() => null);
  if (!response) {
    $("results-status").textContent = history.length ? "Histórico indisponível · exibindo a última lista recebida."
      : "Histórico de execuções indisponível.";
    historySignature = "";
    return;
  }
  const {runs} = response;
  const signature = JSON.stringify(runs.map(run => [run.id, run.state]));
  if (signature === historySignature && !preferredResult) return;
  historySignature = signature;
  history = runs;
  const labels = runs.map(run => [run.id, [run.name, run.condition, names[run.state] ?? run.state, run.id.slice(0, 8)]
    .filter(Boolean).join(" · ")]);
  for (const id of ["results-run", "compare-run"]) {
    const previous = $(id).value;
    $(id).replaceChildren(...(id === "compare-run" ? [new Option("Sem comparação", "")] : []),
      ...labels.map(([value, label]) => new Option(label, value)));
    if ([...$(id).options].some(option => option.value === previous)) $(id).value = previous;
    $(id).disabled = !runs.length;
  }
  if (preferredResult && runs.some(row => row.id === preferredResult)) {
    $("results-run").value = preferredResult;
    preferredResult = null;
  }
  await results();
}

function details(run, round) {
  const s = round.summary;
  const comparison = round.offload;
  const card = text("article", null, "lab-row results-round");
  card.append(text("h3", "Rodada " + round.index),
    text("p", s ? show(s.attempts) + " tentativas · " + show(s.successful_bytes, " B") + " · " +
      show(s.failed_attempts) + " erros · " + show(s.cancelled_attempts) + " cancelamentos" : "Saída parcial sem resumo"));
  const data = [
    ...(s ? [
      ["TTFB p95", show(s.first_body_ms_success?.p95, " ms")],
      ["Tempo total p95", show(s.total_ms_success?.p95, " ms")],
      ["Vazão agregada", show(s.aggregate_bps == null ? null : s.aggregate_bps / 1e6, " Mb/s")],
      ["Vazão média do corpo", show(s.body_bps_success?.mean == null ? null : s.body_bps_success.mean / 1e6, " Mb/s")],
      ["Hit ratio", show(s.request_hit_percent, "%")],
      ["Byte hit ratio", show(s.byte_hit_percent, "%")],
      ["Tentativas por destino", Object.entries(s.attempts_by_destination ?? {}).map(([key, n]) => key + " " + n + " GETs").join(" · ") || "Indisponível"],
    ] : []),
    ["Offload de requisições", show(comparison?.requests, "%")],
    ["Offload de banda", show(comparison?.bytes, "%")],
    ["Origin · demanda atribuída", show(round.attribution?.origin?.demand?.requests) + " requisições · " +
      show(round.attribution?.origin?.demand?.bytes, " B")],
    ["Cache inicial", run.condition],
  ];
  const at = round.attribution;
  if (at?.browser_correlation) {
    const observed = at.browser_correlation;
    data.push(["Player · reconciliação no Edge", observed.matched + " de " + (observed.eligible ?? observed.candidates) +
      " elegíveis · " + observed.hits + " HITs · " + observed.unmatched + " sem correspondência"]);
  }
  const list = text("dl", null, "technical-facts results-round-metrics");
  for (const [label, value] of data) {
    const row = text("div", null);
    row.append(text("dt", label), text("dd", value));
    list.append(row);
  }
  card.append(list);
  return card;
}

async function results() {
  const token = ++resultSequence;
  const selected = $("results-run").value;
  const compared = $("compare-run").value;
  const current = history.find(run => run.id === selected);
  $("results-summary").replaceChildren();
  $("results-charts").replaceChildren();
  $("results-advanced").replaceChildren();
  $("results-downloads").replaceChildren();
  $("results-plan").replaceChildren();
  $("results-download-feedback").textContent = "";
  $("results-content").hidden = $("results-files-jump").hidden = !current;
  $("results-status").dataset.state = current?.state ?? "";
  if (!current) {
    $("results-status").textContent = "Nenhuma execução registrada no workspace.";
    return;
  }
  const other = history.find(run => run.id === compared);
  const compareKeys = run => new Set(run.rounds.map(round => round.attribution?.comparison_key));
  const keys = compareKeys(current);
  const edgeOnly = run => ["B", "C", "D"].includes(run.condition);
  const placement = run => new Set(run.rounds.map(round => round.attribution?.placement_key));
  const samePlacement = (left, right) => {
    const keys = placement(left);
    return keys.size === 1 && !keys.has(null) && !keys.has(undefined) &&
      [...placement(right)].every(key => keys.has(key));
  };
  const comparable = other && current.id !== other.id && current.state === "completed" && other.state === "completed" &&
    current.rounds.length === other.rounds.length && keys.size === 1 && !keys.has(null) && !keys.has(undefined) &&
    [...compareKeys(other)].every(key => keys.has(key)) &&
    (!edgeOnly(current) || !edgeOnly(other) || samePlacement(current, other));
  const networkContrast = other && current.id !== other.id && current.state === "completed" && other.state === "completed" &&
    current.condition === other.condition && current.rounds.length > 0 && current.rounds.length === other.rounds.length &&
    current.rounds.every((round, i) => {
      const left = round.attribution, right = other.rounds[i]?.attribution;
      return left?.demand_key && left.demand_key === right?.demand_key && left.placement_key === right.placement_key &&
        left.network_effective && right.network_effective && left.network_effective !== right.network_effective &&
        left.network_verified && right.network_verified;
    });
  $("results-status").textContent = `${names[current.state]} · ${current.name} · Condição ${current.condition} · seed ${current.seed}` +
    (other ? comparable ? " · Parâmetros e trace compatíveis" : networkContrast ?
      " · Contraste de rede com demanda equivalente" : " · Comparação científica indisponível para este par" : "");
  const plan = await file(selected, "run", "scenario.json").then(blob => blob.text()).then(JSON.parse).catch(() => null);
  if (token !== resultSequence) return;
  const info = text("div");
  if (!plan) info.append(text("p", "Plano indisponível nesta execução."));
  if (plan) {
    info.append(text("p", plan.environment + " · " + plan.mode + " · " + plan.load.groups.length +
      " grupos · " + plan.load.groups.reduce((sum,row) => sum+row.clients,0) + " clientes iniciais"));
    for (const group of plan.load.groups) info.append(text("p", group.id + " · " + group.destination + " · " +
      (group.destination === "automatic" ? policies[group.policy ?? "adaptive"] : "Manual") + " · " +
      group.assets.map(row => row.media_id.slice(-6)+"/"+row.version.slice(-6)+" "+row.profile).join(" · ")));
  }
  if (current.reason) info.append(text("p", current.reason));
  for (const limitation of current.limitations) info.append(text("p", limitation));
  $("results-plan").append(info);
  const overview = text("section", null, "lab-row results-overview");
  overview.append(text("h3", current.rounds.length + (current.rounds.length === 1 ? " rodada registrada" : " rodadas registradas")));
  if (current.reason) overview.append(text("p", current.reason));
  $("results-summary").append(overview, ...current.rounds.map(round => details(current, round)));
  if (comparable || networkContrast) {
    $("results-summary").append(text("h2", (networkContrast ? "Contraste de rede · " : "Comparação · ") + other.id.slice(0,8)),
      ...other.rounds.map(round => details(other, round)));
  }
  function exportGroup(label, part, names) {
    const section = text("fieldset", null, "results-files");
    section.append(text("legend", label));
    for (const name of names) {
      section.append(button(part === "run" ? name : part + " · " + name, async () => {
        const feedback = $("results-download-feedback");
        try {
          const artifact = await file(selected, part, name);
          download(artifact, selected + (part === "run" ? "" : "-" + part) + "-" + name);
          feedback.textContent = "Download solicitado · " + name;
        } catch (error) { feedback.textContent = error.message; }
      }));
    }
    return section;
  }
  $("results-downloads").append(exportGroup("Execução", "run",
    ["scenario.json", "state.json", "events.json", "resources.json", "browser.json"]));
  for (const round of current.rounds) {
    $("results-downloads").append(exportGroup("Rodada " + round.index, "r" + round.index, DATA_FILES));
  }
  const [resources, browser, attempts, sessions, network, observations, wanStart, wanEnd, tcp, manifest, activity] = await Promise.all(
    [["run","resources.json"], ["run","browser.json"], ["r1","requests.json"], ["r1","clients.json"],
      ["r1","network.json"], ["r1","controller.json"], ["r1","wan-demand-start.json"], ["r1","wan.json"], ["r1","tcp.json"],
      ["r1","manifest.json"], ["r1","events.json"]]
      .map(([part,name]) => file(selected,part,name).then(blob => blob.text()).then(JSON.parse).catch(() => null)));
  if (token !== resultSequence) return;
  explainGuide(current, browser, attempts, network);
  if (wanStart && wanEnd) $("results-summary").append(text("p",
    `WAN durante demanda em cache · ${show(wanEnd.attempts-wanStart.attempts)} novas tentativas · ${show(wanEnd.bytes-wanStart.bytes," B contabilizados")}.`));
  if (tcp?.retransmissions) $("results-summary").append(text("p", "Retransmissões TCP nos namespaces locais · " +
    Object.entries(tcp.retransmissions).map(([key,value]) => key + " " + show(value)).join(" · ")));
  if (current.environment === "wan") {
    const rows = await file(selected,"r1","origin.jsonl").then(blob=>blob.text()).then(body =>
      body.trim().split("\n").filter(Boolean).map(line=>JSON.parse(line))).catch(() => []);
    if (token !== resultSequence) return;
    for (const [key,label] of [["administrative_wait_s","Espera de admissão no gateway"],["wan_headers_s","HTTP até cabeçalhos da VPS após admissão"]]) {
      const plot = rows.filter(row=>Number.isFinite(row[key]));
      if (plot.length) $("results-advanced").append(lineChart(label,
        plot.map((row,index)=>[row.admitted_utc_epoch-plot[0].admitted_utc_epoch,row[key]*1000]),"ms"));
    }
  }
  if (other && browser?.length && plan?.browser_plan && other.state === "completed" && current.state === "completed") {
    const [referencePlan, referenceBrowser] = await Promise.all([["run","scenario.json"],["run","browser.json"]].map(([part,name]) =>
      file(other.id,part,name).then(blob=>blob.text()).then(JSON.parse).catch(()=>null)));
    if (token !== resultSequence) return;
    const p = plan.browser_plan, q = referencePlan?.browser_plan;
    const reference = referenceBrowser?.find(row => row.terminal_status === "ended");
    const session = browser.find(row => row.terminal_status === "ended");
    if (q && reference && session && current.environment === other.environment &&
        ["media_id","version","edge","play_seconds"].every(key=>p[key]===q[key]) &&
        (p.quality===q.quality || JSON.stringify(plan.network_plan)===JSON.stringify(referencePlan.network_plan))) {
      $("results-summary").append(text("p","Comparação exploratória de QoE com a mesma publicação, recorte e Edge."));
      for (const [key,label] of [["startup_ms","Início do player (ms)"],["stall_seconds","Interrupções (s)"],
        ["avg_played_bitrate_bps","Bitrate médio apresentado (kb/s)"]]) {
        const value = row => Number.isFinite(row.metrics[key])
          ? row.metrics[key] / (key === "avg_played_bitrate_bps" ? 1000 : 1) : null;
        const chart=bars(label,{[current.name + " · " + current.id.slice(0,4)]:value(session),
          [other.name + " · " + other.id.slice(0,4)]:value(reference)});
        if (chart) $("results-charts").prepend(chart);
      }
    }
  }
  if (resources?.samples?.length) {
    const start = Date.parse(resources.samples[0].utc);
    for (const name of ["origin", "edge1", "edge2", "generator", "portal", "ingress", "catalog"]) {
      const slice = resources.samples.map(row => [0.001*(Date.parse(row.utc)-start),
        row.services?.find(server => server.service === name)]);
      if (slice.some(([,row]) => row)) {
        $("results-advanced").append(lineChart("CPU / quota · "+name, slice.map(([t,row]) => [t,row?.cpu_percent_of_quota]), "%"),
          lineChart("Memória · "+name, slice.map(([t,row]) => [t,row?.memory_bytes == null ? null : row.memory_bytes/1048576]), "MiB"));
      }
    }
  }
  if (attempts) {
    const data = attempts.filter(row => row.phase === "demand" && row.requested);
    const lesson = /^guia-([^-]+)-/.exec(current.name)?.[1];
    const generatorStart = Date.parse(manifest?.started_utc);
    const markers = [
      ...interventionMarkers(networkEvents(network), row => (Date.parse(row.utc) - generatorStart)/1000),
      ...interventionMarkers(activity ?? [], row => row.decision_utc && Number.isFinite(generatorStart) ?
        (Date.parse(row.decision_utc) - generatorStart)/1000 : row.offset_ms/1000),
    ];
    if (!lesson || ["cache","latency","impairments"].includes(lesson)) {
      $("results-charts").append(lineChart("Tempo HTTP por objeto", data.map(row => [row.completed_ms/1e3,row.total_ms]), "ms", "s", {markers}),
        lineChart("TTFB por objeto", data.map(row => [row.completed_ms/1e3,row.first_body_ms]), "ms", "s", {markers}));
    }
    if (!lesson || lesson === "bandwidth") $("results-charts").append(lineChart("Vazão dos objetos",
      data.map(row => [row.completed_ms/1e3,row.body_bps == null ? null : row.body_bps/1e6]), "Mb/s", "s", {markers}));
    const routes = new Map();
    for (const row of data) if (row.client_id) {
      if (!routes.has(row.destination)) routes.set(row.destination, new Set());
      routes.get(row.destination).add(row.client_id);
    }
    $("results-summary").append(text("p", "Clientes observados por rota na rodada 1 · " +
      [...routes].map(([dest,rows]) => dest + " " + rows.size).join(" · ")));
  }
  if (sessions) $("results-summary").append(text("p", "Clientes da rodada 1 · " + sessions.length +
    " registrados · " + sessions.filter(row => row.state === "completed").length + " concluídos"));
  renderNetworkResults(network, observations, browser);
  if (browser) for (const item of browser) {
    $("results-summary").append(text("p", "QoE real · " + item.session_id + " · início " +
      show(item.metrics.startup_ms," ms") + " · interrupção " + show(item.metrics.stall_seconds," s") +
      " · qualidade apresentada " + (item.metrics.played_quality ?? "indisponível") +
      " · mudanças de qualidade " + show(item.metrics.quality_switches)));
  }
}

function bars(title, data) {
  const values = Object.entries(data ?? {}).filter(([, value]) => Number.isFinite(value));
  if (!values.length) return null;
  const chart = text("figure", null, "lab-row");
  chart.append(text("figcaption", title));
  const list = text("ul", null, "guide-bars");
  const max = Math.max(1, ...values.map(([,value]) => value));
  for (const [label, value] of values) {
    const row = text("li");
    const meter = document.createElement("meter");
    meter.max = max;
    meter.value = value;
    meter.setAttribute("aria-label", label);
    row.append(text("span", label), meter, text("span", show(value)));
    list.append(row);
  }
  chart.append(list);
  return chart;
}

function explainGuide(run, browser, attempts, network) {
  const id = run.name?.match(/^guia-([a-z]+)-/)?.[1];
  if (!guides[id]) return;
  const card = text("section", null, "lab-row");
  card.append(text("h3", "O que esta rodada mostrou"));
  const summary = run.rounds[0]?.summary;
  if (id === "abr") {
    for (const row of browser ?? []) {
      const {startup_ms, stall_count, stall_seconds, avg_played_bitrate_bps, quality_switches, effective_resolution} = row.metrics;
      card.append(text("p", `Início ${show(startup_ms," ms")} · ${show(stall_count)} interrupção(ões), ${show(stall_seconds," s")} · ` +
        `bitrate apresentado ${show(avg_played_bitrate_bps == null ? null : avg_played_bitrate_bps/1e6," Mb/s")} · ${show(quality_switches)} troca(s) · resolução ${effective_resolution ? effective_resolution.width+"×"+effective_resolution.height : "indisponível"}.`));
    }
    if (!browser?.length) card.append(text("p", "Nenhuma sessão do player foi registrada nesta rodada."));
  } else if (summary) {
    const n = summary.successful_attempts;
    card.append(text("p", `${show(n)} respostas bem-sucedidas · ${show(summary.failed_attempts)} falhas · TTFB p95 ${show(summary.first_body_ms_success?.p95," ms")}.`));
    if (id === "cache") {
      const chart = bars("Estados observados do cache · requisições", summary.cache_states);
      if (chart) $("results-charts").prepend(chart);
      const observation = Object.entries(summary.cache_states ?? {}).map(([key,value]) => `${value} ${key === "unavailable" ? "sem indicação de cache" : key}`).join(" · ");
      if (observation) card.append(text("p", observation + ". Compare com a próxima condição mantendo mídia, representação e trace."));
    }
    if (id === "routing") {
      const routes = {};
      for (const row of attempts ?? []) if (row.phase === "demand" && row.requested && row.group_id === "automaticos" && row.client_id) {
        (routes[row.destination] ??= new Set()).add(row.client_id);
      }
      const chart = bars("Clientes automáticos observados na demanda", Object.fromEntries(
        Object.entries(routes).map(([edge, clients]) => [edge, clients.size])));
      if (chart) $("results-charts").prepend(chart);
      card.append(text("p", chart ? "O gráfico conta clientes automáticos distintos por rota. A carga dirigida permanece separada."
        : "Nenhuma rota de cliente automático foi observada na demanda."));
    }
    if (id === "bandwidth") {
      card.append(text("p", `Vazão agregada observada ${show(summary.aggregate_bps == null ? null : summary.aggregate_bps/1e6," Mb/s")}. Compare com a rodada livre mantendo os clientes e o trace.`));
      const clients = {};
      for (const row of attempts ?? []) if (row.phase === "demand" && row.kind === "segment" &&
          row.status === 200 && row.client_id && Number.isFinite(row.body_bps)) {
        (clients[row.client_id] ??= []).push(row.body_bps);
      }
      const chart = bars("Vazão média dos segmentos por cliente (Mb/s)", Object.fromEntries(
        Object.entries(clients).map(([id,values])=>[id,values.reduce((sum,bps)=>sum+bps,0)/values.length/1e6])));
      if (chart) $("results-charts").prepend(chart);
    }
    const applied = network?.events?.filter(row => row.event === "applied") ?? [];
    for (const row of applied) card.append(text("p", "Tratamento confirmado · " + profileName(row.profile)));
  } else {
    card.append(text("p", "A rodada ainda não tem observações de demanda."));
  }
  if (run.environment === "wan") card.append(text("p",
    "Buscas à VPS podem incluir espera da janela experimental. O tratamento de rede aparece separadamente."));
  if (run.state !== "completed") card.append(text("p", "Dados parciais. Confira o estado e o motivo da execução."));
  $("results-summary").append(card);
}

function networkEvents(network) {
  return (network?.events ?? []).filter(row => ["applied", "restored"].includes(row.event))
    .map(row => ({...row, type:"network_"+row.event, utc:row.confirmed?.utc ?? row.utc}));
}

function renderNetworkResults(network, observations, browser) {
  if (!network?.demand_epoch) return;
  const epoch = network.demand_epoch.monotonic_s;
  const markers = interventionMarkers(networkEvents(network),
    row => (row.confirmed?.monotonic_s ?? row.monotonic_s)-epoch);
  const chart = $("results-charts");
  const results = $("results-summary");
  const card = text("div", "Rede · rodada 1", "lab-row");
  const drops = [], rate = [], delay = [];
  for (const row of network.events) {
    const offset = row.monotonic_s == null ? null : row.monotonic_s - epoch;
    if (row.event === "applied") {
      card.append(text("p", "Kernel confirmou " + profileName(row.profile) + " · " +
        show(offset, " s · ") + show(row.administrative_s, " s de aplicação")));
      rate.push([Math.max(0, offset), row.profile.rate_mbps]);
      if (delay.length) delay.push([Math.max(0, offset), delay.at(-1)[1]]);
      delay.push([Math.max(0, offset), row.profile.delay_ms]);
    }
    if (row.event === "restored") {
      const count = Object.values(row.counters).flatMap(item => item.qdiscs)
        .filter(item => item.kind === "netem").map(item => item.drops);
      if (count.length) drops.push([offset, count.reduce((sum,n) => sum+n,0)]);
      if (rate.length) rate.push([offset, rate.at(-1)[1]], [offset, null]);
      if (delay.length) delay.push([offset, delay.at(-1)[1]], [offset, 0]);
      card.append(text("p", "Baseline restaurado · " + show(offset, " s")));
    }
    if (row.event === "error" || row.event === "restore_failed") card.append(text("p", row.detail));
  }
  if (network.error) card.append(text("p", network.error));
  results.append(card);
  if (delay.length) chart.append(lineChart("Atraso por sentido confirmado no kernel", delay, "ms"),
    lineChart("Limite agregado confirmado no kernel", rate, "Mb/s"));
  if (drops.length) chart.append(lineChart("Drops da fila no fechamento de cada perfil", drops, "pacotes"));
  for (const id of ["edge-01", "edge-02"]) for (const kind of ["delivery", "browser", "generator"]) {
    const samples = (observations ?? []).filter(row => Number.isFinite(row.offset_s)).map(row => {
      const part = row.edges?.find(edge => edge.edge_id === id)?.[kind];
      return [row.offset_s, kind === "delivery" ? part?.last?.latency_ms : part?.latency_ms];
    });
    if (samples.some(([, value]) => Number.isFinite(value))) {
      const labels = {delivery: "Diagnóstico interno → Edge → Origin", browser: "Navegador → Edge → Origin",
        generator: "Gerador → Edge → Origin"};
      (kind === "delivery" ? $("results-advanced") : chart).append(lineChart(labels[kind] + " · " + id, samples, "ms"));
    }
  }
  for (const session of browser ?? []) {
    const start = (Date.parse(session.started_utc) - Date.parse(network.demand_epoch.utc)) / 1000;
    if (!Number.isFinite(start) || !session.series?.length) continue;
    for (const [index,title,unit,scale] of [[1,"Buffer real","s",1], [2,"Bitrate real","Mb/s",1e6],
      [3,"Estimativa ABR","Mb/s",1e6], [4,"Goodput de segmento","Mb/s",1e6]]) {
      const data = session.series.map(row => [start + row[0]/1000, row[index] == null ? null : row[index]/scale]);
      if (data.some(([,value]) => Number.isFinite(value))) chart.append(lineChart(title + " · sessão " + session.session_id.slice(0,8), data, unit, "s", {markers}));
    }
    const markers = session.stalls?.map(([offset,duration]) => [start+offset/1000, duration/1000]) ?? [];
    if (markers.length) chart.append(lineChart("Interrupções confirmadas · sessão " + session.session_id.slice(0,8), markers, "s"));
  }
}

export async function playbackPermission() {
  if (!cfg?.experiment) return {run: null, experimental: false};
  const value = await control("/api/lab").catch(error => {
    if (cfg.environment !== "wan" || platform?.active || platform?.wan_experiment) throw error;
    return null;
  });
  if (!value?.online && (cfg.environment !== "wan" || value?.active || value?.wan_experiment)) {
    throw new Error("Runner local indisponível.");
  }
  if (value?.active && (!value.active.browser_allowed || value.active.state !== "running")) {
    throw new Error("A reprodução está reservada ao plano da execução atual.");
  }
  if (cfg.environment === "wan" && value?.active && (!value.wan_experiment || !(value.wan?.open || value.wan?.sealed))) {
    throw new Error("O caminho experimental WAN ainda não está disponível.");
  }
  if (cfg.environment === "wan" && value?.active?.browser_plan && !value.wan?.sealed) {
    throw new Error("A saída WAN ainda não foi bloqueada para o recorte.");
  }
  return {run: value?.active?.id ?? null, playback:value?.active?.browser_plan ?? null, direct_origin: value?.active ? cfg.experiment_origin : null,
    network_epoch: value?.active?.demand_epoch ?? null, w2: value?.active?.w2 ?? null,
    condition: {environment:cfg.environment, case:value?.active?.condition ?? null, mode:value?.active?.mode ?? null,
      quick_network_at_start:value?.quick?.network?.profile ?? null,
      quick_virtual_routes_at_start:value?.quick?.clients?.groups?.quick?.routes ?? null}};
}

export async function reservePlayback(run, sessionId) {
  await act({op:"browser-start", run_id:run, payload:{session_id:sessionId}});
}

export async function reportPlaying(run, sessionId, stamp) {
  await act({op:"browser-playing",run_id:run,payload:{session_id:sessionId,playing_utc:stamp}});
}

export async function reportPlayback(run, payload) {
  if (run) await act({op:"browser", run_id:run, payload});
}

$("add-group").onclick = independent(async () => {
  const entry = group();
  if (platform?.active) await act({op:"add", run_id:platform.active.id, group:entry.id, payload:entry});
  else {
    if (draft.some(row => row.id === entry.id)) throw new Error("Identificador de grupo já existe.");
    draft.push(entry);
  }
  groups();
}, "group-status");
$("start-explore").onclick = independent(async () => {
  $("lab-mode").value = "exploratory";
  $("lab-repetitions").value = 1;
  await submit();
}, "group-status");
$("lab-start").onclick = independent(submit);
$("lab-validate").onclick = independent(async () => {
  const {budget} = await control("/api/lab/scenario", "POST", scenario());
  wanReview = true;
  $("lab-status").textContent = "Plano válido · até " + show(budget.request_attempts) + " tentativas e " +
    show(budget.bytes / 1048576, " MiB") + " de demanda · " + show(budget.demand_seconds, " s");
});
$("lab-export").onclick = independent(async () => {
  const clean = await control("/api/lab/scenario", "POST", scenario());
  jsonFile(clean.scenario, "minicdn-cenario.json");
});
$("lab-import").onchange = async event => {
  try {
    const selected = event.target.files[0];
    if (!selected || selected.size > 48*1024) throw new Error("Arquivo JSON fora do limite.");
    const parsed = JSON.parse(await selected.text());
    const {scenario: clean} = await control("/api/lab/scenario", "POST", parsed);
    imported = parsed;
    plannedNetwork = structuredClone(clean.network_plan);
    renderNetworkPlan();
    draft = structuredClone(parsed.load.groups);
    $("lab-mode").value = clean.mode; $("lab-condition").value = clean.condition;
    $("lab-seed").value = clean.load.seed; $("lab-repetitions").value = clean.repetitions;
    $("lab-browser").checked = clean.browser;
    for (const [key,id] of Object.entries(fields)) $(id).value = clean.load.global_limits[key];
    $("lab-status").textContent = "Cenário importado · " + draft.length + " grupos";
    groups();
    renderClients();
  } catch (error) {
    $("lab-status").textContent = error.message;
  } finally { event.target.value = ""; }
};
const cancel = independent(async () => {
  const run = platform.active?.id;
  if (!run) return;
  await act({op:"cancel", run_id:run});
  $("lab-status").textContent = "Aguardando fechamento das conexões e restauração do cache e das filas…";
  state = await wait(() => control("/api/lab/runs/"+run), row => finish.has(row.state), 100);
  $("group-status").textContent = state.state === "cancelled" ? "Cancelamento confirmado pelo Runner." :
    "A execução já terminou · " + (names[state.state] ?? state.state) + ".";
  await timeline(state);
  await refreshLab();
});
$("cancel-run").onclick = cancel;
$("lab-cancel").onclick = cancel;
$("results-run").onchange = results;
$("compare-run").onchange = results;
$("results-files-jump").onclick = () => {
  const section = $("results-exports");
  section.open = true;
  section.querySelector("summary").focus({preventScroll:true});
  section.scrollIntoView({block:"start"});
};
$("guide-form").onsubmit = event => {
  event.preventDefault();
  void independent(async () => {
    const plan = currentGuidePlan();
    const {scenario:clean, budget} = await control("/api/lab/scenario", "POST", plan);
    reviewedGuide = clean;
    if (clean.browser_plan) reviewedPreparation = {media:catalogue.get(guideValues.assetKey).media, budget};
    wanReview = true;
    $("guide-status").textContent = clean.prepare_only ? "Confira a estimativa. O vídeo comum volta a ficar disponível quando a preparação terminar."
      : clean.browser ? "Confira a estimativa. O botão de play aparece após o aquecimento."
      : `Plano validado · até ${budget.request_attempts} tentativas de demanda · ${show(budget.demand_seconds," s")} · ${show(budget.bytes/1048576," MiB da demanda")}.`;
  }, "guide-status")();
};
$("guide-run").onclick = independent(async () => {
  if (!reviewedGuide) return;
  const key = currentGuide;
  const values = {...guideValues};
  const id = await submit(reviewedGuide);
  guideRun = {id, key, values, plan:reviewedGuide, media:catalogue.get(values.assetKey)?.asset};
  $("guide-status").textContent = "Rodada enviada. Acompanhe a preparação abaixo.";
  liveGuide();
  // O progresso fica no painel ao lado do player.
}, "guide-status");
$("guide-next").onclick = nextCondition;
$("guide-results").onclick = () => {
  preferredResult = state?.id ?? null;
  void refreshHistory();
};
$("guide-player").onclick = () => {
  const plan = platform?.active?.browser_plan;
  if (!plan || platform.active.state !== "running") return;
  $("advanced-drawer").hidden = true;
  if (location.hash !== "#laboratorio") $("player-screen").scrollIntoView({block:"center"});
  window.dispatchEvent(new CustomEvent("lab-prepare-player", {detail:{
    media:plan.media_id, edge:plan.edge, quality:plan.quality,
  }}));
};
for (const id of ["lab-mode", "lab-condition"]) $(id).addEventListener("change", syncButtons);
$("lab-advanced").addEventListener("toggle", () => {
  if ($("lab-advanced").open) $("lab-network-settings").open = true;
});
$("wan-limits-form").addEventListener("submit", event => event.preventDefault());
$("wan-open").addEventListener("click", independent(async () => {
  if (!$("wan-limits-form").reportValidity()) return;
  await act({op:"wan-open", payload:{attempts:num("wan-attempts"), mib:num("wan-mib"), seconds:num("wan-minutes")*60}});
  $("wan-message").textContent = "Janela aberta. Execute a rodada quando estiver pronto.";
  await refreshLab();
}, "wan-message"));
window.addEventListener("hashchange", () => { void refreshLab(); });
setInterval(refreshLab, 1400);
