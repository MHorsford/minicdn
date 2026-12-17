import {policies} from "./controller.mjs";

const number = new Intl.NumberFormat("pt-BR", {maximumFractionDigits: 2});
const missing = "Indisponível";
const display = (value, unit = "") => Number.isFinite(value) ? number.format(value) + unit : missing;
const destinations = {"edge-01":"Edge 01", "edge-02":"Edge 02", origin:"Origin direto", automatic:"Automático"};
const workloads = {paced:"Ritmado", saturation:"Saturação", burst:"Rajada", mixed:"Misto"};
const arrivals = {simultaneous:"Simultânea", gradual:"Gradual", random:"Aleatória"};
const place = value => (destinations[value] ?? value) || missing;
const confirmed = new Set(["edge-01", "edge-02", "origin"]);
const states = new Set(["completed", "failed", "cancelled"]);

function node(tag, content, className) {
  const element = document.createElement(tag);
  if (content != null) element.textContent = content;
  if (className) element.className = className;
  return element;
}

function sum(rows, key) {
  return rows.every(row => Number.isFinite(row[key])) ? rows.reduce((total, row) => total + row[key], 0) : null;
}

function allocations(rows, observed) {
  const totals = new Map();
  for (const row of rows) {
    const entries = observed ? Object.entries(row.routes ?? {}) : [[row.destination, row.clients]];
    let reported = 0;
    for (const [key, count] of entries) {
      if (!Number.isFinite(count)) continue;
      const point = (observed && !confirmed.has(key)) || !key ? "Não confirmado" : place(key);
      totals.set(point, (totals.get(point) ?? 0) + count);
      reported += count;
    }
    if (observed && Number.isFinite(row.active) && row.active > reported) {
      totals.set("Não confirmado", (totals.get("Não confirmado") ?? 0) + row.active - reported);
    }
  }
  return [...totals];
}

function bars(entries, empty, scale) {
  if (!entries.length) return [node("p", empty, "clients-no-sample")];
  const list = node("ul", null, "clients-bars");
  for (const [destination, count] of entries) {
    const row = node("li");
    const track = node("span", null, "clients-track");
    const fill = node("span");
    track.setAttribute("aria-hidden", "true");
    fill.style.width = (scale ? 100 * count / scale : 0) + "%";
    track.append(fill);
    row.append(node("span", destination), track, node("strong", display(count)));
    list.append(row);
  }
  return [list];
}

export function createClientsView(root, {remove, command, names}) {
  const $ = id => root.querySelector("#" + id);
  const say = (id, value) => { if ($(id).textContent !== value) $(id).textContent = value; };
  const signatures = new Map();
  function replace(id, data, render) {
    const next = JSON.stringify(data);
    if (signatures.get(id) === next) return;
    signatures.set(id, next);
    $(id).replaceChildren(...render());
  }

  let data, source = "draft", roundKey, selected, quantityContext, quantityEdited = false;
  let selectedRow, actionRun;
  const quantity = $("client-group-quantity");
  const list = $("group-list");
  function focusInspector() {
    const compact = matchMedia("(max-width: 900px)").matches;
    $("clients-inspector-title").focus({preventScroll:compact});
    if (compact) $("clients-inspector").scrollIntoView({block:"start"});
  }

  function setSource(next) {
    const hadFocus = list.contains(document.activeElement);
    source = next;
    selected = null;
    render(data);
    if (hadFocus) $("clients-source-" + next).focus();
  }
  $("clients-source-round").onclick = () => setSource("round");
  $("clients-source-draft").onclick = () => setSource("draft");
  list.onclick = event => {
    const button = event.target.closest("button[data-group]");
    if (!button) return;
    selected = button.dataset.group;
    render(data);
    focusInspector();
  };
  $("clients-inspector-close").onclick = () => {
    const opener = [...list.querySelectorAll("button")].find(button => button.dataset.group === selected);
    selected = null;
    render(data);
    opener?.focus();
  };
  quantity.oninput = () => { quantityEdited = true; };
  $("client-group-remove").onclick = () => remove(selected);
  $("clients-round-actions").onsubmit = event => {
    event.preventDefault();
    void command({op:"resize", run_id:actionRun, group:selected, count:quantity.valueAsNumber});
  };
  $("client-group-stop").onclick = () => command({op:"stop", run_id:actionRun, group:selected});

  function render(input) {
    data = input;
    const {draft, platform, session, enabled, pending, failed, wan} = data;
    const active = platform?.active;
    const online = platform?.online && failed !== "platform";
    const matching = active && active.id === session?.id;
    const round = active || (states.has(session?.state) ? session : null);
    const live = (active ? matching : Boolean(round)) ? session?.live : null;
    const groups = live?.groups ? Object.entries(live.groups).map(([id, row]) => ({id, ...row})) : null;
    const currentSample = online && !failed && matching && active.state === "running";
    const lastSample = Boolean(groups && !currentSample);
    const nextRound = round?.id;
    if (nextRound !== roundKey) {
      roundKey = nextRound;
      source = round ? "round" : "draft";
      selected = null;
    }
    const roundSource = source === "round";
    const rows = roundSource ? (groups ?? []) : draft;
    const runnerState = !enabled ? "disabled" : failed === "platform" ? "offline" : !platform ? "checking" : online ? "online" : "offline";
    $("clients-runner").dataset.state = runnerState;
    say("clients-runner", {disabled:"Runner desabilitado", checking:"Consultando Runner", online:"Runner disponível",
      offline:"Runner indisponível"}[runnerState]);
    say("clients-round", round ? (names[round.state] ?? round.state) : online ? "Sem execução ativa" : "Rodada indisponível");
    $("clients-round").dataset.state = round?.state ?? "";
    say("clients-run-description", round
      ? [round.id, (!active || matching) ? session?.reason : null, failed === "round" ? "Leitura dos grupos indisponível" : null].filter(Boolean).join(" · ")
      : "A sessão do navegador pertence ao Streaming.");
    $("cancel-run").hidden = !active;

    const totals = groups && {configured:sum(groups, "configured"), active:sum(groups, "active"), starting:sum(groups, "starting")};
    say("clients-planned", display(sum(draft, "clients")));
    say("clients-group-count", draft.length ? (draft.length === 1 ? "1 grupo" : display(draft.length) + " grupos") : "Sem grupos");
    for (const key of ["configured", "active", "starting"]) {
      const id = "clients-" + key;
      say(id, display(totals?.[key]));
      $(id).toggleAttribute("data-missing", totals?.[key] == null);
    }
    say("clients-active-note", lastSample ? "Último retrato recebido" : "Consumidores virtuais");
    say("clients-starting-note", lastSample ? "Último retrato recebido" : "Estado do gerador");

    const planned = allocations(draft, false);
    const observed = allocations(groups ?? [], true);
    const observedEmpty = !groups ? "Nenhuma amostra de rotas disponível."
      : totals.active === 0 ? "Nenhum consumidor ativo no retrato." : "Rotas indisponíveis neste retrato.";
    say("clients-observed-tag", lastSample ? "Último retrato" : "Rodada");
    const scale = Math.max(0, ...[...planned, ...observed].map(([, count]) => count));
    replace("clients-planned-routes", [planned, scale], () => bars(planned, "Nenhum destino configurado no rascunho.", scale));
    replace("clients-observed", [observed, observedEmpty, scale], () => bars(observed, observedEmpty, scale));

    $("clients-sources").hidden = !round;
    $("clients-source-round").setAttribute("aria-pressed", String(roundSource));
    $("clients-source-draft").setAttribute("aria-pressed", String(!roundSource));
    $("clients-group-head").hidden = !rows.length;
    $("clients-groups-empty").hidden = Boolean(rows.length);
    say("clients-group-amount-label", roundSource ? "Ativos" : "Planejados");
    say("clients-empty-title", roundSource ? "Sem grupos reportados na rodada" : "Nenhum grupo no rascunho");
    say("clients-empty-text", roundSource ? "Os grupos aparecem quando há um retrato do gerador."
      : "Adicione grupos na configuração avançada do Laboratório para acompanhar o plano aqui.");

    const focusedGroup = list.contains(document.activeElement) ? document.activeElement.dataset.group : null;
    const rowLabels = rows.map(row => [row.id, place(row.destination), display(roundSource ? row.active : row.clients)]);
    replace("group-list", [source, rowLabels], () => rowLabels.map(([id, destination, count]) => {
      const item = node("li");
      const button = node("button", null, "clients-group-button");
      button.type = "button";
      button.dataset.group = id;
      button.setAttribute("aria-controls", "clients-inspector");
      button.setAttribute("aria-label", [id, "Destino configurado " + destination, (roundSource ? "Ativos " : "Planejados ") + count].join(", "));
      button.append(node("strong", id), node("span", destination), node("span", count, "clients-group-count"), node("span", "›", "clients-chevron"));
      button.lastChild.setAttribute("aria-hidden", "true");
      item.append(button);
      return item;
    }));
    if (focusedGroup && !list.contains(document.activeElement)) {
      [...list.querySelectorAll("button")].find(button => button.dataset.group === focusedGroup)?.focus({preventScroll:true});
    }
    selectedRow = rows.find(row => row.id === selected);
    for (const button of list.querySelectorAll("button")) button.setAttribute("aria-pressed", String(button.dataset.group === selected));
    renderInspector({active, online:online && !failed, session, matching, roundSource, pending, wan, lastSample});

    const delivery = Object.entries(live?.delivery ?? {});
    say("clients-delivery-tag", delivery.length ? display(delivery.length) + (delivery.length === 1 ? " destino" : " destinos") : "");
    replace("group-delivery", delivery, () => delivery.length ? delivery.map(([destination, row]) => {
      const entry = node("section", null, "clients-delivery-row");
      const metrics = node("dl", null, "clients-facts");
      metrics.append(...factPairs([
        ["Tentativas GET", display(row.attempts)], ["Volume", display(row.bytes, " B")],
        ["Taxa acumulada", display(row.aggregate_bps == null ? null : row.aggregate_bps / 1e6, " Mb/s")],
        ["Erros", display(row.errors)], ...(row.cancelled == null ? [] : [["Canceladas", display(row.cancelled)]]),
        ["Cache", Object.entries(row.cache ?? {}).map(([key, value]) =>
          (key === "unavailable" ? missing : key) + " " + display(value)).join(" · ") || missing],
      ]));
      entry.append(node("h3", place(destination)), metrics);
      return entry;
    }) : [node("p", "Sem registros de demanda no retrato da rodada.", "clients-no-sample")]);

    const replies = new Map();
    for (const {observed_edge} of live?.recent ?? []) {
      const label = observed_edge === "edge-01" || observed_edge === "edge-02" ? place(observed_edge) : "Sem Edge confirmado";
      replies.set(label, (replies.get(label) ?? 0) + 1);
    }
    $("clients-edge-replies").hidden = !replies.size;
    replace("clients-edge-reply-counts", [...replies], () => [...replies].map(([label, count]) => {
      const item = node("li", label + " ");
      item.append(node("strong", display(count)));
      return item;
    }));

    const quick = platform?.quick;
    const quickGroups = Object.values(quick?.clients?.groups ?? {});
    $("clients-quick").hidden = !quick?.clients && !quick?.last_clients;
    say("clients-quick-summary", "Carga do player, independente da rodada. " + (online && quick?.clients
      ? "Meta " + display(quick.target) + " · ativos " + display(quickGroups.length ? sum(quickGroups, "active") : null)
      : "Acompanhamento atual indisponível."));
  }

  function factPairs(entries) {
    return entries.map(([label, value]) => {
      const pair = node("div");
      pair.append(node("dt", label), node("dd", value ?? missing));
      return pair;
    });
  }

  function renderInspector({active, online, session, matching, roundSource, pending, wan, lastSample}) {
    const row = selectedRow;
    const hasRow = Boolean(row);
    const inspector = $("clients-inspector");
    inspector.toggleAttribute("data-selected", hasRow);
    say("clients-inspector-title", row?.id ?? "Inspeção do grupo");
    say("clients-inspector-source", !row ? "Selecione um grupo na lista." : roundSource
      ? (lastSample ? "Último retrato da rodada" : "Grupo da rodada") : "Grupo em configuração");
    $("clients-inspector-close").hidden = !row;
    $("clients-inspector-facts").hidden = !row;
    $("clients-draft-actions").hidden = !row || roundSource;
    $("client-group-remove").disabled = Boolean(active) || pending;
    $("clients-round-actions").hidden = !row || !roundSource || !active;
    const key = row && roundSource ? session.id + "/" + row.id : null;
    if (key !== quantityContext) {
      say("clients-inspector-feedback", "");
      quantityEdited = false;
      quantityContext = key;
    }
    if (key && !pending && quantity.valueAsNumber === row.configured) quantityEdited = false;
    if (key && !quantityEdited && document.activeElement !== quantity) quantity.value = row.configured ?? "";
    actionRun = matching ? active.id : null;
    const editing = Boolean(online && matching && active.mode === "exploratory" && active.state === "running" &&
      !active.w2 && session.active_engine && row && !row.stopped);
    quantity.disabled = $("client-group-apply").disabled = !editing || wan || pending;
    $("client-group-stop").disabled = !editing || pending;
    say("clients-action-context", active?.w2 ? "Alterações de grupo bloqueadas durante a campanha W2."
      : row?.stopped ? "O grupo foi encerrado."
      : editing && wan ? "A janela WAN fixa a quantidade do grupo."
      : editing ? "A nova quantidade depende da confirmação do Runner."
      : "Alterações disponíveis em rodada exploratória em execução.");

    if (!row) return;
    const details = [
      ["Destino configurado", place(row.destination)], ["Carga de trabalho", workloads[row.workload] ?? row.workload],
    ];
    if (roundSource) {
      const reportedPolicies = [...new Set((session.live?.activity ?? [])
        .filter(event => event.group_id === row.id && event.policy).map(event => policies[event.policy] ?? event.policy))];
      details.push(...(row.stopped ? [["Estado do grupo", "Encerrado"]] : []),
        ["Políticas nos eventos", reportedPolicies.join(" · ") || missing],
        ["Configurados", display(row.configured)], ["Ativos", display(row.active)], ["Aguardando entrada", display(row.starting)],
        ["Concluídos", display(row.completed)], ["Cancelados", display(row.cancelled)], ["Falhas", display(row.failed)],
        ["Rotas dos ativos", allocations([row], true).map(([destination, count]) => destination + " · " + display(count)).join(" / ") ||
          (row.active === 0 ? "Sem consumidores ativos" : missing)], ["Tentativas GET", display(row.attempts)],
        ["Volume", display(row.bytes, " B")], ["Ocorrências", Object.entries(row.errors ?? {})
          .map(([error, count]) => error + " · " + display(count)).join(" / ") || (row.errors ? "Sem registro" : missing)]);
    } else {
      details.push(["Planejados", display(row.clients)], ["Política", row.destination === "automatic" ?
        (policies[row.policy] ?? row.policy) : policies.manual], ["Entrada", arrivals[row.arrival] ?? row.arrival],
        ["Janela de entrada", display(row.spread_s, " s")], ["Duração", display(row.duration_s, " s")],
        ["Limite por consumidor", display(row.max_requests, " objetos")], ["Intervalo da rajada", display(row.interval_s, " s")],
        ["Mídias e perfis", (row.assets ?? []).map(({media_id, version, profile}) =>
          [media_id, version, profile].filter(Boolean).join(" / ")).join(" · ") || missing]);
    }
    replace("clients-inspector-facts", details, () => factPairs(details));
  }

  return {render};
}
