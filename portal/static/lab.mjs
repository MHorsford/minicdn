import {control, policies} from "./controller.mjs";
import {lineChart} from "./charts.mjs";
import {mediaPath} from "./network.mjs";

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
  "origin.jsonl", "edges.jsonl", "attribution.json", "corpus.json"];
let cfg = null;
let state = null;
let platform = null;
let draft = [];
let imported = null;
let catalogue = new Map();
let refreshInFlight = false;
let actionInFlight = false;
let history = [];
let historySignature = "";
let resultSequence = 0;
let resultRefresh = "";
let lastPanelAge = null;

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
  const response = await fetch(`/api/lab/runs/${run}/files/${part}/${name}`, {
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
    const row = await get();
    if (accept(row)) return row;
    await delay(300);
  }
  throw new Error("Prazo do controle esgotado. Consulte o estado antes de repetir.");
}

async function act(raw) {
  const {receipt} = await control("/api/lab/commands", "POST", raw);
  const answer = await wait(() => control("/api/lab/receipts/" + receipt), entry => entry.status !== "pending");
  if (answer.status !== "accepted") throw new Error(answer.error);
  return answer.result;
}

function syncButtons() {
  const available = cfg?.experiment && platform?.online && !actionInFlight;
  const active = platform?.active;
  const editing = active?.state === "running" && active?.mode === "exploratory";
  $("add-group").textContent = editing ? "Adicionar à execução" : "Adicionar ao plano";
  $("add-group").disabled = !available || (Boolean(active) && !editing);
  for (const id of ["start-explore", "lab-start", "lab-validate"]) $(id).disabled = !available || Boolean(active);
  for (const id of ["cancel-run", "lab-cancel"]) $(id).disabled = !available || !active || active.state === "stopping";
  for (const id of ["lab-export", "lab-import"]) $(id).disabled = !cfg?.experiment;
}

function labelEnvironment() {
  const info = $("environment");
  if (!cfg) return;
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
  info.textContent = "Laboratório isolado · upstream " + (platform?.upstream ?? "aguardando") +
    " · Runner " + (platform?.online ? "online" : "indisponível") +
    (services ? " · " + services + " serviços verificados" : "") + (cache ? " · " + cache : "") +
    (age != null ? " · amostra " + age + " s atrás" : "");
}

export function initLab(config) {
  cfg = config;
  labelEnvironment();
  syncButtons();
  $("group-policy").replaceChildren(...Object.entries(policies).filter(([key]) => key !== "manual")
    .map(([key, label]) => new Option(label, key)));
  if (config.experiment) void refreshLab();
  else {
    $("lab-status").textContent = "Inicie o Experiment Runner para usar este painel.";
    $("group-status").textContent = "Controle de grupos disponível no laboratório isolado.";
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
        label: item.title + " · " + version.slice(-6) + " · " + (profile === "fixed" ? "Fixa" : profile)});
    }
  }
  $("group-assets").replaceChildren(...[...catalogue].map(([key, entry]) =>
    new Option(entry.label, key, false, selected.has(key))));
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
  return {...imported, schema_version: 1, environment: "local", mode, condition: $("lab-condition").value,
    repetitions: num("lab-repetitions"), browser: mode === "exploratory" && $("lab-browser").checked,
    load: {...imported?.load, schema_version: 1, name: imported?.load?.name ?? "portal-local",
      seed: num("lab-seed"), mode: mode === "scientific" ? "frozen" : "exploratory",
      global_limits: Object.fromEntries(Object.entries(fields).map(([key, id]) => [key, num(id)])),
      groups: draft}};
}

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

async function submit() {
  const validated = await control("/api/lab/scenario", "POST", scenario());
  const action = await act({op: "submit", scenario: validated.scenario});
  $("lab-status").textContent = "Execução enviada · " + action.id;
  await refreshLab();
}

function groups() {
  const live = state?.live;
  const active = platform?.active;
  const area = $("group-list");
  // Preserve um valor de resize que o operador esteja digitando.
  if (!area.contains(document.activeElement)) {
    area.replaceChildren(...(live && active ? Object.entries(live.groups).map(([id, row]) => {
      const card = text("div", id, "lab-row");
      card.append(text("p", "Configurados " + row.configured + " · iniciando " + row.starting + " · ativos " + row.active +
        " · concluídos " + row.completed + " · cancelados " + row.cancelled + " · falhas " + row.failed));
      card.append(text("p", "Rotas ativas " + (Object.entries(row.routes).map(([key, count]) => key + " " + count).join(" · ") || "—") +
        " · " + show(row.attempts) + " GETs · " + show(row.bytes, " B")));
      const edit = document.createElement("div");
      edit.className = "actions";
      const input = document.createElement("input");
      input.type = "number"; input.min = 0; input.max = 20; input.value = row.configured;
      input.setAttribute("aria-label", "Quantidade de clientes de " + id);
      const disabled = active.mode !== "exploratory" || active.state !== "running" || row.stopped;
      edit.append(input, button("Aplicar quantidade", independent(() => act({op: "resize", run_id: state.id, group: id,
        count: Number(input.value)}), "group-status"), disabled),
      button("Encerrar grupo", independent(() => act({op: "stop", run_id: state.id, group: id}), "group-status"), disabled));
      card.append(edit);
      return card;
    }) : draft.map(row => {
      const card = text("div", row.id, "lab-row");
      card.append(text("p", row.clients + " · " + row.destination + " · " + row.workload));
      card.append(button("Remover do plano", () => { draft = draft.filter(group => group.id !== row.id); groups(); }));
      return card;
    })));
  }
  $("group-delivery").replaceChildren(...Object.entries(active ? live?.delivery ?? {} : {}).map(([dest, data]) => {
    const card = text("div", dest, "lab-row");
    card.append(text("p", show(data.attempts) + " GETs · " + show(data.bytes, " B") + " · " +
      show(data.aggregate_bps == null ? null : data.aggregate_bps / 1e6, " Mb/s") + " · " + show(data.errors) + " erros · " +
      Object.entries(data.cache).map(([status, count]) => status + " " + count).join(" · ")));
    return card;
  }));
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
      text("li", row.utc + " · " + (row.state ? names[row.state] : row.event))));
  }).catch(() => {}) : Promise.resolve();
}

async function refreshLab() {
  if (!cfg?.experiment || refreshInFlight || document.hidden) return;
  refreshInFlight = true;
  try {
    platform = await control("/api/lab");
    if (platform.active) state = await control("/api/lab/runs/" + platform.active.id);
    else if (state && !finish.has(state.state)) state = await control("/api/lab/runs/" + state.id);
    labelEnvironment();
    if (platform.active) $("group-status").textContent = names[platform.active.state] + " · " + platform.active.id;
    else $("group-status").textContent = platform.online ? "Runner local disponível." : "Runner local indisponível.";
    if (platform.updated_utc !== lastPanelAge && state && !$("laboratorio").hidden) {
      lastPanelAge = platform.updated_utc;
      await timeline(state);
    }
    groups();
    if (!$("resultados").hidden) await refreshHistory();
  } catch {
    $("lab-status").textContent = "Observação do Runner indisponível.";
  } finally {
    refreshInFlight = false;
    syncButtons();
  }
}

async function refreshHistory() {
  const {runs} = await control("/api/lab/runs");
  const signature = JSON.stringify(runs.map(run => [run.id, run.state]));
  if (signature === historySignature) return;
  historySignature = signature;
  history = runs;
  const labels = runs.map(run => [run.id, run.condition + " · " + names[run.state] + " · " + run.id.slice(0, 8)]);
  for (const id of ["results-run", "compare-run"]) {
    const previous = $(id).value;
    $(id).replaceChildren(...(id === "compare-run" ? [new Option("Sem comparação", "")] : []),
      ...labels.map(([value, label]) => new Option(label, value)));
    if ([...$(id).options].some(option => option.value === previous)) $(id).value = previous;
  }
  await results();
}

function details(run, round) {
  const s = round.summary;
  const comparison = round.offload;
  const card = text("div", "Rodada " + round.index, "lab-row");
  card.append(text("p", "Saída " + (s ? show(s.attempts) + " tentativas" : "parcial sem resumo") +
    (s ? " · " + show(s.successful_bytes, " B") + " · " + show(s.failed_attempts) + " erros · " +
      show(s.cancelled_attempts) + " cancelamentos" : "")));
  if (s) {
    card.append(text("p", "TTFB p95 " + show(s.first_body_ms_success?.p95, " ms") +
      " · Total p95 " + show(s.total_ms_success?.p95, " ms") + " · vazão agregada " +
      show(s.aggregate_bps == null ? null : s.aggregate_bps / 1e6, " Mb/s") + " · vazão média do corpo " +
      show(s.body_bps_success?.mean == null ? null : s.body_bps_success.mean / 1e6, " Mb/s")));
    card.append(text("p", "Hit ratio " + show(s.request_hit_percent, "%") +
      " · Byte hit ratio " + show(s.byte_hit_percent, "%") +
      " · " + Object.entries(s.attempts_by_destination ?? {}).map(([key,n]) => key+" "+n+" GETs").join(" · ")));
  }
  card.append(text("p", "Offload de requisições " + show(comparison?.requests, "%") +
    " · Offload de banda " + show(comparison?.bytes, "%")));
  const at = round.attribution;
  card.append(text("p", "Origin · " + show(at?.origin?.demand?.requests) + " requisições atribuídas · " +
    show(at?.origin?.demand?.bytes, " B") + " · cache inicial " + run.condition));
  return card;
}

async function results() {
  const token = ++resultSequence;
  const selected = $("results-run").value;
  const compared = $("compare-run").value;
  const current = history.find(run => run.id === selected);
  $("results-summary").replaceChildren();
  $("results-charts").replaceChildren();
  $("results-downloads").replaceChildren();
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
  $("results-status").textContent = `${names[current.state]} · ${current.name} · Condição ${current.condition} · seed ${current.seed}` +
    (other ? comparable ? " · Parâmetros e trace compatíveis" : " · Comparação científica indisponível para este par" : "");
  const plan = await file(selected, "run", "scenario.json").then(blob => blob.text()).then(JSON.parse).catch(() => null);
  if (token !== resultSequence) return;
  const info = text("div", "Plano da execução", "lab-row");
  if (plan) {
    info.append(text("p", plan.environment + " · " + plan.mode + " · " + plan.load.groups.length +
      " grupos · " + plan.load.groups.reduce((sum,row) => sum+row.clients,0) + " clientes iniciais"));
    for (const group of plan.load.groups) info.append(text("p", group.id + " · " + group.destination + " · " +
      (group.destination === "automatic" ? policies[group.policy ?? "adaptive"] : "Manual") + " · " +
      group.assets.map(row => row.media_id.slice(-6)+"/"+row.version.slice(-6)+" "+row.profile).join(" · ")));
  }
  if (current.reason) info.append(text("p", current.reason));
  for (const limitation of current.limitations) info.append(text("p", limitation));
  $("results-summary").append(info, ...current.rounds.map(round => details(current, round)));
  if (comparable) {
    $("results-summary").append(text("h2", "Comparação com " + other.id.slice(0,8)),
      ...other.rounds.map(round => details(other, round)));
  }
  for (const name of ["scenario.json", "state.json", "events.json", "resources.json", "browser.json"]) {
    $("results-downloads").append(button(name, async () => {
      try { download(await file(selected, "run", name), selected+"-"+name); }
      catch (error) { $("results-status").textContent = error.message; }
    }));
  }
  for (const round of current.rounds) for (const name of DATA_FILES) {
    const part = "r" + round.index;
    $("results-downloads").append(button(part+" · "+name, async () => {
      try { download(await file(selected, part, name), selected+"-"+part+"-"+name); }
      catch (error) { $("results-status").textContent = error.message; }
    }));
  }
  const [resources, browser, attempts, sessions] = await Promise.all(
    [["run","resources.json"], ["run","browser.json"], ["r1","requests.json"], ["r1","clients.json"]]
      .map(([part,name]) => file(selected,part,name).then(blob => blob.text()).then(JSON.parse).catch(() => null)));
  if (token !== resultSequence) return;
  if (resources?.samples?.length) {
    const start = Date.parse(resources.samples[0].utc);
    for (const name of ["origin", "edge1", "edge2", "generator", "portal", "ingress", "catalog"]) {
      const slice = resources.samples.map(row => [0.001*(Date.parse(row.utc)-start),
        row.services?.find(server => server.service === name)]);
      if (slice.some(([,row]) => row)) {
        $("results-charts").append(lineChart("CPU / quota · "+name, slice.map(([t,row]) => [t,row?.cpu_percent_of_quota]), "%"),
          lineChart("Memória · "+name, slice.map(([t,row]) => [t,row?.memory_bytes == null ? null : row.memory_bytes/1048576]), "MiB"));
      }
    }
  }
  if (attempts) {
    const data = attempts.filter(row => row.phase === "demand" && row.requested);
    $("results-charts").append(lineChart("Tempo HTTP · rodada 1", data.map(row => [row.completed_ms/1e3,row.total_ms]), "ms"),
      lineChart("Vazão do corpo · rodada 1", data.map(row => [row.completed_ms/1e3,row.body_bps == null ? null : row.body_bps/1e6]), "Mb/s"));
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
  if (browser) for (const item of browser) {
    $("results-summary").append(text("p", "QoE real · " + item.session_id + " · início " +
      show(item.metrics.startup_ms," ms") + " · interrupção " + show(item.metrics.stall_seconds," s")));
  }
}

export async function playbackPermission() {
  if (!cfg?.experiment) return {run: null, experimental: false};
  const value = await control("/api/lab");
  if (!value.online) throw new Error("Runner local indisponível.");
  if (value.active && (!value.active.browser_allowed || value.active.state !== "running")) {
    throw new Error("A reprodução está reservada ao plano da execução atual.");
  }
  return {run: value.active?.id ?? null, experimental: true};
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
    draft = structuredClone(parsed.load.groups);
    $("lab-mode").value = clean.mode; $("lab-condition").value = clean.condition;
    $("lab-seed").value = clean.load.seed; $("lab-repetitions").value = clean.repetitions;
    $("lab-browser").checked = clean.browser;
    for (const [key,id] of Object.entries(fields)) $(id).value = clean.load.global_limits[key];
    $("lab-status").textContent = "Cenário importado · " + draft.length + " grupos";
    groups();
  } catch (error) {
    $("lab-status").textContent = error.message;
  } finally { event.target.value = ""; }
};
const cancel = independent(async () => {
  const run = platform.active?.id;
  if (!run) return;
  await act({op:"cancel", run_id:run});
  $("lab-status").textContent = "Aguardando fechamento das conexões e restauração do cache…";
  state = await wait(() => control("/api/lab/runs/"+run), row => finish.has(row.state), 100);
  await timeline(state);
  await refreshLab();
});
$("cancel-run").onclick = cancel;
$("lab-cancel").onclick = cancel;
$("results-run").onchange = results;
$("compare-run").onchange = results;
window.addEventListener("hashchange", () => { void refreshLab(); });
setInterval(refreshLab, 1400);
