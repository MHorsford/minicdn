import {publicFetch, sourceBase} from "./public-access.mjs";
import {mountAppNavigation} from "./app-navigation.mjs";

import {browserCachePolicy, getCatalog, mediaPath, observedLoader} from "./network.mjs";
import {continuousBuffer, Session} from "./session.mjs";
import {mountCatalog, paintPublicationArt} from "./catalog.mjs";
import {mountPlayer} from "./player.mjs";
import {initLab, showTechnicalArea, playbackPermission, reportPlayback, reportPlaying, reservePlayback, setLabCatalogue, setQuickPlayback} from "./lab.mjs";
import {interventionLabel, interventionMarkers, lineChart} from "./charts.mjs";
import {configureInfrastructure, initInfrastructure, markInfrastructureUnavailable, renderInfrastructure} from "./infrastructure.mjs";
import {control, leasePath, policies, probeAccess, probeBrowser, transfer, verifyRoute} from "./controller.mjs";

let continuousRoutingAvailable = false;
const $ = id => document.getElementById(id);
const video = $("video");
const run = crypto.randomUUID();
const number = new Intl.NumberFormat("pt-BR", {maximumFractionDigits: 1});
const clock = new Intl.DateTimeFormat("pt-BR", {timeStyle: "medium"});
const format = (value, unit) => value == null ? "—" : number.format(value) + unit;
const profileName = name => name === "auto" ? "Automática (ABR)" : name === "fixed" ? "Fixa" : name ?? "—";
const view = {items: [], byId: new Map(), refreshing: false, catalogAt: null, catalogError: null};
let sources = [];
let catalogOrigin;
let experimentCatalog;
let wanProfile = false;
let publicDemo = false;
let current;
let activePlayer;
let controllerEnabled = false;
let choosing = false;
let refreshingEdges = false;
let eventsRendered = 0;
let requestsRendered = 0;
let seriesRendered = "";
let playerUi;
const catalog = mountCatalog($("catalog-home"), openPublication, () => catalogOrigin);

function openPublication(id) {
  if (!view.byId.has(id)) return;
  const handoff = $("catalog-handoff");
  handoff.hidden = false;
  if (activePlayer || choosing) {
    handoff.textContent = activePlayer
      ? "Há uma sessão em andamento. Encerre-a para escolher outro vídeo."
      : "Uma sessão está sendo iniciada. Aguarde antes de escolher outro vídeo.";
  } else {
    $("asset").value = id;
    qualitySelect();
    handoff.textContent = "Revise a fonte, o modo e a qualidade. Em seguida, selecione Iniciar sessão.";
  }
  location.hash = "reproducao";
}

function option(name, value, disabled = false) {
  const result = new Option(name, value);
  result.disabled = disabled;
  return result;
}

function item() { return view.byId.get($("asset").value); }

function updateForm() {
  const active = Boolean(activePlayer) || choosing;
  $("start").disabled = !item() || !sources.length || active;
  $("play-overlay").disabled = $("start").disabled;
  $("stop").disabled = !activePlayer;
  $("policy-wrap").hidden = $("source").value !== "automatic";
  $("policy").disabled = active;
  $("playback-mode").disabled = active;
  updateModeStatus();
  $("asset").disabled = !view.items.length || active;
  $("source").disabled = !sources.length || active;
  $("quality").disabled = !!activePlayer?.session.fields.clip_seconds || (activePlayer?.item ?? item())?.stream_type !== "adaptive";
  $("export").disabled = !current;
  playerUi?.updateForm({
    title: (activePlayer?.item ?? item())?.title,
    selected: Boolean(item()),
    active: Boolean(activePlayer),
    choosing,
    locked: Boolean(activePlayer?.session.fields.w2),
  });
}

function updateModeStatus() {
  $("playback-mode-status").textContent = activePlayer ?
    ({experimental:"Experimental ativo. ", normal:"Normal ativo. "}[activePlayer.session.fields.browser_cache_mode] ??
      "Modo sem confirmação. ") +
      "Encerre a sessão para mudar o modo." :
    $("playback-mode").value === "experimental" ?
      "Experimental selecionado. A fonte será verificada ao iniciar." :
      "Normal selecionado. O navegador segue a política da fonte.";
}

function qualitySelect() {
  const selected = item();
  const art = $("player-cover");
  art.hidden = !selected;
  paintPublicationArt(art, selected, catalogOrigin, true);
  const quality = $("quality");
  const previous = quality.value;
  const choices = selected?.stream_type === "adaptive" ? [
    option("Automática (ABR)", "auto"),
    ...selected.qualities.map(q => option(q.profile + " · " + q.width + " × " + q.height, q.profile)),
  ] : [option("Fixa", "fixed")];
  const details = $("media-details");
  details.hidden = !selected;
  if (selected) {
    details.textContent = [selected.stream_type === "adaptive" ? "HLS adaptativo" : "HLS fixo",
      format(selected.duration_seconds, " s de mídia"), format(selected.segment_seconds, " s por segmento alvo")].join(" · ");
  }
  quality.replaceChildren(...choices);
  if (choices.some(o => o.value === previous)) quality.value = previous;
  updateForm();
}

function renderCatalogStatus() {
  const label = $("catalog-status");
  label.dataset.state = view.refreshing ? "loading" : view.catalogError ? "error"
    : view.catalogAt !== null && view.items.length === 0 ? "empty" : "neutral";
  if (view.refreshing) {
    label.textContent = "Atualizando catálogo…";
  } else if (view.catalogError) {
    const age = view.catalogAt === null ? "" : " Cópia desatualizada de " + clock.format(view.catalogAt) +
      " (" + Math.floor((Date.now() - view.catalogAt) / 1000) + " s atrás).";
    label.textContent = view.catalogError + age;
  } else if (view.catalogAt !== null) {
    label.textContent = view.items.length ? view.items.length + " no catálogo · " + clock.format(view.catalogAt) :
      "Catálogo vazio · " + clock.format(view.catalogAt);
  } else {
    label.textContent = "Aguardando catálogo…";
  }
  catalog.update(view.items, label.dataset.state, label.textContent);
}

let lastCatalogLabState;

async function refreshCatalog() {
  if (!catalogOrigin || view.refreshing) return;
  view.refreshing = true;
  $("refresh").disabled = $("catalog-refresh").disabled = true;
  renderCatalogStatus();
  try {
    let origin = catalogOrigin;
    if (wanProfile) {
      const lab = await control("/api/lab").then(state => {
        lastCatalogLabState = state;
        return state;
      }).catch(() => lastCatalogLabState);
      if (lab?.active?.prepared_id || lab?.active?.w2) return;
      if (lab?.active || lab?.wan_experiment) {
        if (!lab.active?.browser_allowed || lab.active.state !== "running" || !lab.wan_experiment) return;
        origin = experimentCatalog;
      }
    }
    const items = await getCatalog(origin);
    if (origin !== catalogOrigin) {
      for (const item of items) delete item.thumbnail_path;
    }
    const previous = $("asset").value;
    view.items = items;
    view.byId = new Map(items.map(row => [row.id, row]));
    view.catalogAt = Date.now();
    view.catalogError = null;
    if (!activePlayer) displayCatalog(previous);
    setLabCatalogue(items);
  } catch (error) {
    view.catalogError = error.message.startsWith("Catálogo") || error.message.startsWith("O catálogo") ?
      error.message : "Não foi possível atualizar o catálogo.";
  } finally {
    view.refreshing = false;
    $("refresh").disabled = $("catalog-refresh").disabled = false;
    renderCatalogStatus();
  }
}

function displayCatalog(previous) {
  $("asset").replaceChildren(...(view.items.length ? view.items.map(row => option(row.title, row.id)) :
    [option(view.catalogAt ? "Sem vídeos publicados" : "Aguardando catálogo", "")]));
  if (view.byId.has(previous)) $("asset").value = previous;
  qualitySelect();
}

function cacheDisplay(row) {
  if (!row) return "—";

  if (row.transport === "browser-cache") {
    return row.cache_status_header
      ? row.cache_status_header + " (cache do navegador)"
      : "Cache do navegador";
  }

  if (row.cache_status) return row.cache_status;

  if (row.cache_status_header) {
    return row.cache_status_header + " (não confirmado)";
  }

  return "Não identificado";
}

function renderHistory(id, rows, getText) {
  $(id).replaceChildren(...[...rows].sort((a,b) => b.offset_ms-a.offset_ms).slice(0,40).map(row => {
    const li = document.createElement("li");
    li.textContent = format(row.offset_ms / 1000, " s") + " • " + getText(row);
    return li;
  }));
}

const eventLabels = {
  start: "Ação de iniciar", first_playing: "Início da reprodução", first_frame: "Primeiro quadro",
  playing: "Retomada", waiting: "Espera sinalizada", stall_start: "Interrupção confirmada",
  stall_end: "Fim da interrupção", paused: "Pausa", seeking: "Busca na linha do tempo",
  seeked: "Busca concluída", quality_requested: "Qualidade solicitada", quality_downloaded: "Qualidade baixada",
  quality_presented: "Qualidade apresentada", fragment_changed: "Fragmento no cursor",
  hls_error: "Erro HLS", ended: "Fim do vídeo", stopped: "Sessão encerrada",
  error: "Falha da sessão", "autoplay-blocked": "Reprodução bloqueada pelo navegador",
};

function render() {
  renderCatalogStatus();
  if (!current) return;
  const s = current.summary();
  const segment = current.requests.findLast(row => row.kind === "segment" && !row.error);
  const networkSegment = segment?.transport === "network" ? segment : null;
  $("segment-ttfb").textContent = format(networkSegment?.first_byte_ms, " ms");
  $("segment-response").textContent = format(networkSegment?.total_ms, " ms");
  $("request-hit-ratio").textContent = format(s.cache_statistics.request_hit_percent, "%");
  $("startup").textContent = format(s.startup_ms, " ms");
  $("first-frame").textContent = format(s.first_frame_ms, " ms");
  $("buffer").textContent = format(s.buffer_seconds, " s");
  $("stalls").textContent = format(s.stall_count, "");
  $("stall-time").textContent = format(s.stall_seconds, " s");
  $("ratio").textContent = format(s.rebuffering_ratio_percent, "%");
  $("resolution").textContent = s.effective_resolution ?
    s.effective_resolution.width + " × " + s.effective_resolution.height : "—";
  $("bitrate").textContent = format(s.avg_played_bitrate_bps == null ? null : s.avg_played_bitrate_bps / 1e6, " Mb/s");
  $("throughput").textContent = format(s.last_segment_throughput_bps == null ? null : s.last_segment_throughput_bps / 1e6, " Mb/s");
  $("switches").textContent = format(s.quality_switches, "");
  $("abr-estimate").textContent = format(s.abr_estimate_bps == null ? null : s.abr_estimate_bps / 1e6, " Mb/s");
  $("errors").textContent = format(s.request_errors, "");
  $("cache").textContent = cacheDisplay(
    current.requests.findLast(
      r => r.kind === "segment" && !r.error
    )
  );
  $("requested").textContent = profileName(s.requested_quality);
  $("downloaded").textContent = profileName(s.downloaded_quality);
  $("presented").textContent = profileName(s.played_quality);
  const revision = [current.series.length, current.requests.length, current.events.length].join("/");
  if (seriesRendered !== revision) {
    seriesRendered = revision;
    const markers = interventionMarkers(current.events, row => row.offset_ms/1000);
    const domain = [0, Math.max(0, ...markers.map(([x]) => x),
      ...current.requests.map(row => row.offset_ms/1000), (current.series.at(-1)?.offset_ms ?? 0)/1000)];
    const options = {markers, domain};
    $("stream-series").replaceChildren(
      lineChart("Buffer contínuo", current.series.map(row => [row.offset_ms/1000, row.buffer_s]), "s", "s", options),
      lineChart("Vazão do segmento", current.requests.map(row => [row.offset_ms/1000,
        row.throughput_bps == null ? null : row.throughput_bps/1e6]).sort((a,b) => a[0]-b[0]), "Mb/s", "s", options),
      lineChart("Bitrate reproduzido", current.series.map(row => [row.offset_ms/1000,
        row.bitrate_bps == null ? null : row.bitrate_bps/1e6]), "Mb/s", "s", options));
  }
  const total = s.cache_statistics;
  const amounts = [
    ["Sessão", current.fields.session_id.slice(0, 12)],
    ["Duração", format(s.duration_seconds, " s")],
    ["HIT / MISS confirmados", total.eligible ? total.hits + " / " + total.misses : "—"],
    ["Byte hit ratio", format(total.byte_hit_percent, "%")],
    ...Object.entries(total.stages).map(([key,row]) => [
      {"network":"Rede confirmada","browser-cache":"Cache do navegador","unconfirmed":"Sem confirmação"}[key],
      row.requests + " GETs · " + format(row.bytes, " B"),
    ]),
  ];
  $("delivery-totals").replaceChildren(...amounts.map(([name, value]) => {
    const row = document.createElement("div"), key = document.createElement("dt"), content = document.createElement("dd");
    key.textContent = name; content.textContent = value; row.append(key, content); return row;
  }));
  if (eventsRendered !== current.events.length) {
    const filter = $("event-filter").value.toLowerCase();
    renderHistory("events", current.events.filter(row => !filter ||
      ((interventionLabel(row) ?? eventLabels[row.type] ?? row.type) + " " + (row.detail ?? "")).toLowerCase().includes(filter)), row =>
      (interventionLabel(row) ?? eventLabels[row.type] ?? row.type) + (typeof row.profile === "string" ? " · " + profileName(row.profile) : "") +
      (row.detail ? " · " + row.detail : ""));
    eventsRendered = current.events.length;
  }
  if (requestsRendered !== current.requests.length) {
    const filter = $("request-filter").value;
    const object = $("object-filter").value;
    renderHistory("requests", current.requests.filter(row =>
      (!filter || row.transport === filter) && (!object || row.kind === object)), row => {
      const tail = row.path?.split("/").at(-1) ?? "Objeto recusado";
      return (row.representation ? row.representation + "/" : "") + tail + " · " +
        (row.status ?? "—") + (row.error ? " · " + row.error : "") + (" · " + cacheDisplay(row)) +
        (row.request_id ? " · " + row.request_id : "") +
        (object && row.throughput_bps != null ? " · " + format(row.throughput_bps/1e6, " Mb/s") : "");
    });
    requestsRendered = current.requests.length;
  }
}

function levelQuality(player, level) {
  if (player.item.stream_type === "fixed") {
    const q = player.item.qualities[0];
    return {profile: q.profile ?? "fixed", width: q.width, height: q.height, bitrate: q.average_bandwidth_bps};
  }
  const variant = player.hls.levels[level];
  const q = player.item.qualities.find(q => q.width === variant?.width && q.height === variant?.height);
  return q ? {profile:q.profile, width:q.width, height:q.height, bitrate:q.average_bandwidth_bps} : null;
}

function applyQuality(player, requested, initial = false) {
  if (player.item.stream_type !== "adaptive") return;
  const level = requested === "auto" ? -1 : player.hls.levels.findIndex(
    (_entry, index) => levelQuality(player, index)?.profile === requested);
  if (requested !== "auto" && level < 0) {
    finish("error", "A qualidade escolhida não consta no manifesto.");
    return;
  }
  if (initial && level >= 0) player.hls.startLevel = level;
  player.hls.currentLevel = level;
}

function matches(quality, width, height) {
  return quality && (!quality.width || Math.abs(quality.width - width) <= 2) &&
    (!quality.height || quality.height === height);
}

function bindFrames(player) {
  const onFrame = (now, frame) => {
    if (activePlayer !== player) return;
    const width = video.videoWidth || frame.width;
    const height = video.videoHeight || frame.height;
    const pos = frame.mediaTime;
    const f = player.fragment;
    const fragMatches = f && pos >= f.start - .10 && pos <= f.start + f.duration + .10;
    const quality = player.item.stream_type === "fixed" ? levelQuality(player, 0) :
      fragMatches ? levelQuality(player, f.level) : null;
    player.session.frame(now, matches(quality, width, height) ? quality : null, width, height);
    player.frameId = video.requestVideoFrameCallback(onFrame);
  };
  player.frameId = video.requestVideoFrameCallback(onFrame);
}

function collect(player, now = performance.now()) {
  player.session.sample({
    now, position: video.currentTime, paused: video.paused, seeking: video.seeking,
    rate: video.playbackRate, buffer: video.readyState ? continuousBuffer(video.buffered, video.currentTime) : null,
  });
}

// A seleção automática já mantém sua reserva no Controller. Não duplique.
function directPresence(player, state, keepalive = false) {
  if (!controllerEnabled || player.route || player.session.fields.experiment_id) return Promise.resolve();
  player.presenceSequence = (player.presenceSequence ?? 0) + 1;
  return control("/api/presence", "POST", {session_id:player.session.fields.session_id,
    source:player.source.id, state, sequence:player.presenceSequence}, keepalive).catch(() => {});
}

function finish(status, detail) {
  const player = activePlayer;
  if (!player) return;
  collect(player);
  player.session.end(status, performance.now(), detail);
  activePlayer = null;
  setQuickPlayback(null);
  renderServer(null);
  teardown(player);
  if (player.route) void release(player);
  else void directPresence(player, "ended", true);
  if (player.session.fields.experiment_id) {
    const session = player.session;
    const summary = session.summary();
    const keys = ["startup_ms", "first_frame_ms", "stall_count", "stall_seconds", "active_seconds",
      "rebuffering_ratio_percent", "bytes_received", "cache_statistics", "avg_played_bitrate_bps",
      "played_quality", "abr_estimate_bps", "quality_switches", "last_segment_throughput_bps", "effective_resolution"];
    const stride = Math.max(1, Math.ceil(session.series.length / 128));
    const series = session.series.filter((_, i) => i % stride === 0).map(row =>
      [Math.round(row.offset_ms), row.buffer_s, row.bitrate_bps, row.abr_estimate_bps, row.goodput_bps, row.profile]);
    const stalls = session.events.filter(row => row.type === "stall_end").slice(0,48)
      .map(row => [Math.max(0, row.offset_ms-row.duration_ms), row.duration_ms]);
    // O Resource Timing pode ser publicado logo após o término do player.
    setTimeout(() => {
      const eligible = session.requests.filter(row => row.path && row.status === 200 &&
        Number.isInteger(row.bytes) && Number.isFinite(row.total_ms));
      const requests = eligible.filter(row => row.response_request_id &&
        ["network", "unconfirmed"].includes(row.transport)).slice(0,128)
        .map(row => [row.response_request_id, row.path, row.status, row.bytes, row.utc, row.total_ms, row.transport]);
      void reportPlayback(session.fields.experiment_id, {session_id: session.fields.session_id,
        source_id: player.route?.edge_id ?? session.fields.selection.source_id, run_id: session.fields.run_id,
        started_utc: session.utc, media_id:session.fields.media_id, media_version:session.fields.media_version,
        requested_quality:session.fields.quality, terminal_status:status, ended_utc:session.endedUtc,
        eligible_requests:eligible.length, browser_cache_requests:eligible.filter(row=>row.transport==="browser-cache").length,
        metrics: Object.fromEntries(keys.map(k => [k, summary[k]])), series, stalls, requests}).catch(error => {
          if (current === session && !activePlayer) {
            $("player-status").textContent = "Falha ao registrar a sessão no laboratório. Exporte a sessão pelo player. " + error.message;
          }
        });
    }, 100);
  }
  $("idle").hidden = false;
  $("player-status").textContent = detail ?? (status === "ended" ? "Reprodução concluída." : "Sessão encerrada.");
  displayCatalog(player.item.id);
  render();
}

function teardown(player) {
  clearTimeout(player.deadline);
  clearTimeout(player.w2Deadline);
  if (player.w2OriginalControls !== undefined) video.controls = player.w2OriginalControls;
  clearInterval(player.interval);
  clearInterval(player.pulse);
  video.cancelVideoFrameCallback(player.frameId);
  player.hls.destroy();
  video.pause();
  video.removeAttribute("src");
  video.load();
}

async function sendSamples(player) {
  const batch = player.samples.splice(0, 12);
  if (batch.length) await control(leasePath(player.route, "/metrics"), "POST", {samples: batch});
}

async function release(player) {
  try { await sendSamples(player); } catch { /* A exportação retém as observações locais. */ }
  try { await control(leasePath(player.route), "DELETE", undefined, true); } catch { /* TTL encerra a reserva. */ }
}

function renderServer(player) {
  const active = player?.ready;
  const route = player?.route;
  const source = player?.source;
  $("player-route").hidden = !player;
  $("server-current").textContent = active ? source.label : player ? "Conectando…" : "—";
  const policy = route?.policy ?? "manual";
  $("server-selection").textContent = active
    ? (policy === "manual" ? "Seleção manual" : "Seleção automática · " + policies[policy] +
        (player.session.fields.continuous_routing ? " contínua" : ""))
    : player ? "Preparando a sessão." : "Aguardando reprodução.";
  $("server-reason").hidden = !active;
  if (active) $("server-reason").textContent = route?.reason ?? "Fonte escolhida no player.";
  $("server-reassignment").hidden = !active || !player.reassignment;
  if (active && player.reassignment) {
    $("server-reassignment").textContent = (player.reassignmentKind === "optimization" ?
      "Reatribuição adaptativa · " : "Failover concluído · ") + player.reassignment + " → " + source.label;
  }
}

function recordRoute(session, type, route, context) {
  const fields = {...context, policy:route?.policy ?? "manual",
    decision_id:route?.decision_id ?? null, decision_utc:route?.decision_utc ?? null,
    reason:route?.reason ?? null};
  if (route?.decision_utc && session.peerEvent({...fields, id:route.decision_id,
    type, session_id:route.session_id, utc:route.decision_utc})) return;
  session.event(type, fields);
}

function routeMessage(route) {
  $("route-detail").hidden = !route;
  if (route) $("route-detail").textContent = "Fonte " + sources.find(source => source.id === route.edge_id).label +
    " · " + policies[route.policy] + " · " + route.reason;
}

async function start() {
  const started = performance.now();
  const selected = item();
  const choice = $("source").value;
  let source = sources.find(entry => entry.id === choice);
  if (!selected || activePlayer || choosing || (!source && choice !== "automatic")) return;
  const asset = mediaPath(selected.manifest_path);
  const quality = $("quality").value;
  if (!globalThis.Hls?.isSupported() || !video.requestVideoFrameCallback) {
    $("player-status").textContent = "Navegador sem suporte à reprodução instrumentada.";
    return;
  }
  let route = null;
  const sessionId = crypto.randomUUID();
  let experiment, cachePolicy, admittedAt;
  const mode = $("playback-mode").value;
  choosing = true;
  updateForm();
  routeMessage(null);
  try {
    experiment = await playbackPermission();
    const plan = experiment.playback;
    if (plan && (selected.id !== plan.media_id || asset.version !== plan.version || choice !== plan.edge ||
        quality !== plan.quality || mode !== "experimental")) {
      throw new Error("Use Abrir player da rodada no Laboratório para selecionar o recorte aquecido.");
    }
    if (source?.id === "origin" && experiment.direct_origin) {
      source = {...source, url: experiment.direct_origin, label: "Origin via gateway do experimento"};
    }
    if (controllerEnabled && !plan && (choice === "automatic" || !wanProfile && choice !== "origin" ||
        experiment.run && choice !== "origin")) {
      $("player-status").textContent = "Solicitando rota local…";
      const policy = choice === "automatic" ? $("policy").value : "manual";
      if (choice === "automatic") await probeBrowser(sources, wanProfile && !experiment.run);
      route = await control("/api/sessions", "POST", {
        run_id: run, media_id: selected.id, version: asset.version, profile: quality, policy,
        seed: parseInt(run.replaceAll("-", "").slice(0, 12), 16),
        target: choice === "automatic" ? null : choice,
        continuous: continuousRoutingAvailable && !experiment.run && policy === "adaptive" && choice === "automatic",
      });
      source = verifyRoute(route, sources, selected.manifest_path, policy);
    }
    cachePolicy = await browserCachePolicy(source, mode);
    if (plan && wanProfile) {
      await reservePlayback(experiment.run, sessionId);
      admittedAt = performance.now();
    }
  } catch (error) {
    $("player-status").textContent = error.message;
    if (route && /^[a-f0-9]{32}$/.test(route.session_id)) {
      void control(leasePath(route), "DELETE", undefined, true).catch(() => {});
    }
    return;
  } finally {
    choosing = false;
    updateForm();
  }
  const session = new Session({
    run_id: run, session_id: route?.session_id ?? sessionId, media_id: selected.id, media_version: asset.version,
    stream_type: selected.stream_type, selection: {policy: route?.policy ?? "manual", source_id: source.id,
      decision_id: route?.decision_id ?? null, reason: route?.reason ?? null},
    continuous_routing: Boolean(continuousRoutingAvailable && !experiment.run && route?.policy === "adaptive"),
    experiment_condition:experiment.condition ?? null, w2:experiment.w2 ?? null,
    quality, clip_seconds:experiment.playback?.play_seconds ?? null, experiment_id: experiment.run, experiment_network_epoch: experiment.network_epoch ?? null, browser_cache_mode_requested: mode, browser_cache_mode: mode, browser_cache_policy: cachePolicy,
    catalog_snapshot_utc: new Date(view.catalogAt).toISOString(),
    catalog_snapshot_stale: view.catalogError !== null, hls_js_version: globalThis.Hls.version,
  }, admittedAt ?? started);
  if (admittedAt !== undefined) {
    session.event("experimental_play_admitted", {pre_play_control_ms: admittedAt - started}, admittedAt);
  }
  recordRoute(session, "route_assigned", route, {edge_id:source.id});
  current = session;
  eventsRendered = -1;
  requestsRendered = -1;
  seriesRendered = "";
  startPlayer(selected, source, session, route, null, cachePolicy);
}

function localAutomaticLoadPolicies(maxRetries = 1) {
  // O Controller confirma a falha do Edge antes de autorizar uma única reatribuição.
  // Um retry cobre falhas transitórias e evita que o HLS.js prolongue a detecção.
  return Object.fromEntries(["manifestLoadPolicy", "playlistLoadPolicy", "fragLoadPolicy"].map(key => {
    const policy = Hls.DefaultConfig[key].default;
    const limit = retry => retry && {...retry, maxNumRetry: Math.min(retry.maxNumRetry, maxRetries)};
    return [key, {default: {...policy, errorRetry: limit(policy.errorRetry), timeoutRetry: limit(policy.timeoutRetry)}}];
  }));
}

function startPlayer(selected, source, session, route, reconnect, cachePolicy) {
  const asset = mediaPath(selected.manifest_path);
  routeMessage(route);
  const metered = wanProfile && Boolean(session.fields.experiment_id);
  const hls = new Hls({
    ...(metered ? localAutomaticLoadPolicies(0) : route && route.policy !== "manual"
      ? localAutomaticLoadPolicies() : {}),
    loader: observedLoader(source.url, asset, (row, snapshot) => {
      const deliveredRoute = snapshot?.route ?? route;
      const deliveredSource = snapshot?.source ?? source;
      const currentDecision = deliveredRoute?.decision_id === player.route?.decision_id;
      session.addRequest({...row, source_id: deliveredSource.id, decision_id: deliveredRoute?.decision_id ?? null});
      if (row.error && row.error !== "cancelled") player.lastFailedDecision = deliveredRoute?.decision_id;
      if (currentDecision && deliveredRoute && row.failed_request_id) player.failedRequestId = row.failed_request_id;
      if (currentDecision && deliveredRoute && player.samples.length < 24) {
        const sample = transfer(deliveredRoute, row);
        if (sample) player.samples.push(sample);
      }
      if (currentDecision && player.awaitingRouteDelivery === deliveredRoute?.decision_id &&
          player.awaitingRouteDelivery && row.kind === "segment" && !row.error && row.status === 200) {
        player.awaitingRouteDelivery = null;
        session.event("route_delivery_confirmed", {edge_id:deliveredSource.id, position_s:video.currentTime});
      }
      if (activePlayer === player && row.error === "experimental-policy-unconfirmed") {
        session.fields.browser_cache_mode = null;
        session.fields.browser_cache_policy = null;
        queueMicrotask(() => {
          if (activePlayer === player) finish("error", "A fonte deixou de confirmar o modo Experimental. Inicie uma nova sessão.");
        });
      }
      if (activePlayer === player) render();
    }, cachePolicy, wanProfile && source.id !== "origin" ? metered ? "run" : "live" : null,
    session.fields.continuous_routing ? () => ({base:player.source.url, source:player.source, route:player.route}) : null),
    enableWorker: false, progressive: false, lowLatencyMode: false, maxBufferLength: 6,
    maxMaxBufferLength: 10, backBufferLength: 20, startFragPrefetch: false, startLevel: 0,
    startPosition: reconnect?.position ?? -1,
  });
  const player = {item:selected, source, hls, session, fragment:null, route, reconnect, samples:[], ready:false,
    reassignment:reconnect?.previous ?? null, reassignmentKind:reconnect?.kind ?? null,
    initialCachePolicy:cachePolicy};
  activePlayer = player;
  if (player.session.fields.w2) {
    player.w2OriginalControls = video.controls;
    video.controls = false;
    video.blur();
  }
  renderServer(player);
  setQuickPlayback({session:session.fields.session_id,source:source.id});
  $("idle").hidden = true;
  $("player-status").textContent = "Carregando de " + source.label + "…";
  updateForm();
  hls.on(Hls.Events.MANIFEST_PARSED, () => {
    if (activePlayer !== player) return;
    applyQuality(player, session.requested, true);
    if (activePlayer !== player) return;
    if (player.reconnect?.paused) return;
    video.play().catch(error => {
      if (activePlayer !== player) return;
      if (error.name === "NotAllowedError") finish("autoplay-blocked", "O navegador bloqueou a reprodução. Inicie uma nova sessão.");
      else finish("error", "Não foi possível iniciar a reprodução.");
    });
  });
  hls.on(Hls.Events.FRAG_LOADED, (_type, data) => {
    if (activePlayer !== player || data.frag.type !== "main") return;
    const profile = levelQuality(player, data.frag.level)?.profile ?? null;
    session.downloaded = profile;
    const estimate = hls.bandwidthEstimate;
    if (selected.stream_type === "adaptive" && Number.isFinite(estimate) && estimate > 0) {
      session.abrEstimate = estimate;
    }
    session.event("quality_downloaded", {profile, media_start_s: data.frag.start,
      abr_estimate_bps: session.abrEstimate ?? null});
  });
  hls.on(Hls.Events.FRAG_CHANGED, (_type, {frag}) => {
    if (activePlayer !== player || frag.type !== "main") return;
    player.fragment = frag;
    session.event("fragment_changed", {media_start_s:frag.start, profile:levelQuality(player, frag.level)?.profile ?? null});
  });
  hls.on(Hls.Events.ERROR, (_type, data) => {
    if (activePlayer !== player) return;
    session.event("hls_error", {detail:data.details, fatal:Boolean(data.fatal)});
    if (session.fields.w2 && !data.fatal &&
        ["bufferSeekOverHole", "bufferNudgeOnStall"].includes(data.details)) {
      player.w2AutoSeek = {until: performance.now() + 500, detail: data.details};
    }
    if (data.details === Hls.ErrorDetails.BUFFER_STALLED_ERROR && !data.fatal && !video.paused && !video.seeking) {
      session.wait(performance.now(), video.currentTime, {corroborated:true});
    }
    if (data.fatal) {
      if (player.optimizing && data.type === Hls.ErrorTypes.NETWORK_ERROR) {
        player.pendingFatal = true;
        return;
      }
      if (session.fields.continuous_routing && data.type === Hls.ErrorTypes.NETWORK_ERROR &&
          player.lastFailedDecision && player.lastFailedDecision !== player.route?.decision_id && !player.recoveredOldRoute) {
        recoverAssignedRoute(player);
      } else if (player.route && player.route.policy !== "manual" && (!player.reconnect ||
          (session.fields.continuous_routing && !session.routeFailureUsed)) && data.type === Hls.ErrorTypes.NETWORK_ERROR) {
        void failover(player);
      } else finish("error", "Falha ao reproduzir de " + player.source.label + " (" + data.details + ").");
    }
  });
  player.deadline = setTimeout(() => {
    if (activePlayer === player && !player.ready && !player.failing && !player.reconnect?.paused) finish("error", "Tempo para iniciar esgotado.");
  }, 20000);
  player.interval = setInterval(() => { collect(player); render(); }, 120);
  if (route) {
    const pulse = async () => {
      if (player.pulsing || player.failing || activePlayer !== player) return;
      player.pulsing = true;
      try {
        await control(leasePath(route, "/heartbeat"), "POST", {
          state: !player.ready ? "starting" : video.paused ? "paused" : "active",
        });
        await sendSamples(player);
        if (route.policy !== "manual") await probeBrowser(sources, wanProfile && !session.fields.experiment_id);
        if (session.fields.continuous_routing && activePlayer === player) await optimizeRoute(player);
      } catch {
        session.event("controller_telemetry_unavailable");
      } finally {
        player.pulsing = false;
      }
    };
    void pulse();
    player.pulse = setInterval(pulse, route.heartbeat_s * 1000);
  } else if (controllerEnabled && !session.fields.experiment_id) {
    const pulse = () => {
      if (activePlayer === player) void directPresence(player, !player.ready ? "starting" : video.paused ? "paused" : "active");
    };
    pulse();
    player.pulse = setInterval(pulse, 5000);
  }
  bindFrames(player);
  hls.attachMedia(video);
  hls.loadSource(source.url + selected.manifest_path);
  render();
}

async function optimizeRoute(player) {
  if (activePlayer !== player || !player.ready || player.failing || player.optimizing ||
      video.paused || video.seeking || video.ended || document.hidden) return;
  player.optimizing = true;
  let accepted = false;
  try {
    const samples = await probeAccess(sources);
    if (activePlayer !== player || player.failing || video.paused || video.seeking) return;
    const route = await control(leasePath(player.route, "/optimize"), "POST", {
      decision_id:player.route.decision_id, samples,
    });
    if (activePlayer !== player) return;
    const source = verifyRoute(route, sources, player.item.manifest_path, player.route.policy);
    if (route.session_id !== player.route.session_id) throw new Error("Sessão de reatribuição inválida.");
    if (source.id === player.source.id && route.decision_id === player.route.decision_id) return;
    accepted = true;
    const cachePolicy = await browserCachePolicy(source, player.session.fields.browser_cache_mode);
    if (activePlayer !== player) return;
    const position = Number.isFinite(video.currentTime) ? video.currentTime : 0;
    const previous = player.source;
    if (cachePolicy !== player.initialCachePolicy) throw new Error("Política de cache diferente no novo Edge.");
    // A troca é atômica para as próximas requisições. Não chama stopLoad,
    // loadSource, detachMedia ou teardown: o MediaSource e o buffer permanecem.
    player.samples.length = 0;
    player.failedRequestId = null;
    player.source = source;
    player.route = route;
    player.reassignment = previous.label;
    player.reassignmentKind = "optimization";
    player.awaitingRouteDelivery = route.decision_id;
    player.recoveredOldRoute = false;
    player.session.event("route_optimization", {previous_edge:previous.id, edge_id:source.id, position_s:position,
      buffer_preserved:true});
    recordRoute(player.session, "route_reassigned", route,
      {source_id:source.id, edge_id:source.id, previous_edge:previous.id, position_s:position});
    routeMessage(route);
    renderServer(player);
    setQuickPlayback({session:player.session.fields.session_id,source:source.id});
    render();
  } catch (error) {
    player.session.event("route_optimization_unavailable", {reason:error.message});
    if (accepted && activePlayer === player) finish("error", error.message);
  } finally {
    player.optimizing = false;
    if (activePlayer === player && player.pendingFatal) {
      player.pendingFatal = false;
      if (accepted && !player.recoveredOldRoute) recoverAssignedRoute(player);
      else if (!player.session.routeFailureUsed) void failover(player);
      else finish("error", "Falha após a reatribuição de contingência.");
    }
  }
}

function recoverAssignedRoute(player) {
  if (activePlayer !== player || player.failing) return;
  const position = Number.isFinite(video.currentTime) ? video.currentTime : 0;
  const started = performance.now();
  const paused = video.paused;
  player.session.suspend("route_reconnecting", started);
  player.session.event("route_recovery", {edge_id:player.source.id, position_s:position});
  activePlayer = null;
  teardown(player);
  startPlayer(player.item, player.source, player.session, player.route,
    {position, started, previous:player.reassignment, kind:"optimization", paused}, player.initialCachePolicy);
  if (activePlayer) activePlayer.recoveredOldRoute = true;
}

async function failover(player) {
  if (player.failing) return;
  player.failing = true;
  player.hls.stopLoad();
  const position = Number.isFinite(video.currentTime) ? video.currentTime : 0;
  const started = performance.now();
  player.session.suspend("route_reconnecting", started);
  player.session.event("route_failure", {source_id: player.route.edge_id, position_s: position});
  $("player-status").textContent = "Verificando possibilidade de retomar em outro Edge…";
  try {
    await sendSamples(player);
  } catch { /* O diário local retém a falha original. */ }
  try {
    let route;
    for (const delay of [0, 1500, 1500, 1500, 1500]) {
      if (delay) await new Promise(resolve => setTimeout(resolve, delay));
      if (activePlayer !== player) return;
      try {
        player.session.event("route_reassign_attempt", {source_id: player.route.edge_id});
        route = await control(leasePath(player.route, "/reassign"), "POST", {
          decision_id: player.route.decision_id, failed_request_id: player.failedRequestId ?? null,
        });
        break;
      } catch (error) {
        player.session.event("route_reassign_rejected", {status: error.status ?? null, reason: error.message});
        if (error.status !== 409 || error.message !== "Falha de entrega ainda não confirmada.") throw error;
      }
    }
    if (!route) throw new Error("O Controller não confirmou a indisponibilidade a tempo.");
    if (activePlayer !== player) {
      void control(leasePath(route), "DELETE", undefined, true).catch(() => {});
      return;
    }
    const source = verifyRoute(route, sources, player.item.manifest_path, player.route.policy);
    const cachePolicy = await browserCachePolicy(source, player.session.fields.browser_cache_mode);
    if (activePlayer !== player) {
      void control(leasePath(route), "DELETE", undefined, true).catch(() => {});
      return;
    }
    if (route.session_id !== player.route.session_id || source.id === player.route.edge_id) throw new Error("Troca inválida.");
    activePlayer = null;
    teardown(player);
    recordRoute(player.session, "route_reassigned", route,
      {source_id:source.id, edge_id:source.id, previous_edge:player.source.id, position_s:position});
    player.session.routeFailureUsed = true;
    startPlayer(player.item, source, player.session, route, {position, started, previous:player.source.label, kind:"failure"}, cachePolicy);
  } catch (error) {
    if (activePlayer === player) finish("error", error.message);
  }
}

video.addEventListener("playing", () => {
  if (!activePlayer) return;
  clearTimeout(activePlayer.deadline);
  if (!activePlayer.ready && activePlayer.reconnect) {
    const {position, started} = activePlayer.reconnect;
    const recovery = performance.now() - started;
    activePlayer.session.event("route_resumed", {requested_position_s: position,
      actual_position_s: video.currentTime, recovery_ms: recovery, interruption_ms: recovery});
  }
  activePlayer.ready = true;
  void directPresence(activePlayer, "active");
  renderServer(activePlayer);
  const player = activePlayer;
  const now = performance.now();
  const first = player.session.firstPlaying === null;
  player.session.playing(now);
  if (first && player.session.fields.w2) {
    const fields = player.session.fields;
    const stamp = new Date(performance.timeOrigin + now).toISOString();
    player.w2Deadline = setTimeout(() => {
      if (activePlayer === player) finish("ended", `Janela W2 de ${fields.clip_seconds} s concluída.`);
    }, (fields.clip_seconds ?? 72) * 1000);
    void reportPlaying(fields.experiment_id, fields.session_id, stamp).catch(error => {
      if (activePlayer === player) finish("error", error.message);
    });
  }
  $("player-status").textContent = "Reproduzindo.";
});
video.addEventListener("pause", () => {
  if (activePlayer && !activePlayer.failing && !video.ended && !video.seeking) {
    if (activePlayer.session.fields.w2) {
      finish("stopped", "Sessão W2 interrompida por pausa manual.");
      return;
    }
    activePlayer.session.suspend("paused", performance.now());
    void directPresence(activePlayer, "paused");
    $("player-status").textContent = "Em pausa.";
  }
});
window.addEventListener("lab-playback-ended", event => {
  if (activePlayer?.session.fields.experiment_id === event.detail) {
    finish("stopped", "A janela de demanda terminou.");
  }
});
video.addEventListener("seeking", () => {
  const player = activePlayer;
  if (!player) return;
  const now = performance.now();
  if (!player.session.fields.w2) {
    player.session.suspend("seeking", now);
    return;
  }
  const automatic = player.w2AutoSeek;
  player.w2AutoSeek = null;
  // Os controles nativos estão ocultos na W2. HLS.js pode ajustar o
  // posicionamento inicial e corrigir lacunas durante a reprodução.
  if (!player.ready || (automatic && now <= automatic.until)) {
    player.session.event("w2_internal_seek", {position_s: video.currentTime,
      detail: automatic && now <= automatic.until ? automatic.detail : "startup"}, now);
    if (player.ready) player.session.wait(now, video.currentTime, {corroborated:true});
    return;
  }
  finish("stopped", "Sessão W2 interrompida por busca não reconhecida.");
});
video.addEventListener("seeked", () => {
  if (!activePlayer) return;
  activePlayer.session.event("seeked");
  // Na W2, somente o evento playing real pode iniciar o relógio.
  if (activePlayer.session.fields.w2 && activePlayer.session.firstPlaying === null) return;
  if (!video.paused && video.readyState >= 3) activePlayer.session.playing(performance.now());
});
for (const type of ["waiting", "stalled"]) {
  video.addEventListener(type, () => {
    if (activePlayer && !video.paused && !video.seeking && !video.ended) activePlayer.session.wait(performance.now(), video.currentTime);
  });
}
video.addEventListener("timeupdate", () => {
  const limit = activePlayer?.session.fields.clip_seconds;
  if (limit && !activePlayer.session.fields.w2 && video.currentTime >= limit) finish("ended", "Recorte do experimento concluído.");
});
video.addEventListener("ended", () => finish("ended"));
video.addEventListener("error", () => finish("error", "O navegador não conseguiu decodificar o vídeo."));
$("quality").addEventListener("change", () => {
  if (!activePlayer) return;
  const quality = $("quality").value;
  activePlayer.session.requested = quality;
  activePlayer.session.event("quality_requested", {profile:quality});
  if (activePlayer.hls.levels.length) applyQuality(activePlayer, quality);
  render();
});
$("asset").addEventListener("change", qualitySelect);
$("refresh").addEventListener("click", refreshCatalog);
$("catalog-refresh").addEventListener("click", refreshCatalog);
window.addEventListener("lab-prepare-player", ({detail}) => {
  if (activePlayer || choosing || !view.byId.has(detail.media)) return;
  $("asset").value = detail.media;
  qualitySelect();
  $("source").value = detail.edge;
  $("quality").value = detail.quality;
  $("playback-mode").value = "experimental";
  updateForm();
  if (location.hash === "#laboratorio") location.hash = "reproducao";
  void start();
});
window.addEventListener("quick-use-edge", () => {
  if (activePlayer?.session.fields.selection.source_id !== "origin") return;
  finish("stopped","Transição explícita para o Edge 01.");
  $("source").value = "edge-01";
  void start();
});
window.addEventListener("lab-activity", ({detail:{id, events}}) => {
  if (!activePlayer || activePlayer.session.fields.experiment_id !== id) return;
  const session = activePlayer.session;
  let added = false;
  for (const event of events) {
    if (event.type.startsWith("network_") && event.session_id && event.session_id !== session.fields.session_id) continue;
    if (session.peerEvent(event)) added = true;
  }
  if (added) render();
});

window.addEventListener("wan-before-submit", event => {
  if (activePlayer || choosing) event.preventDefault();
});
$("event-filter").addEventListener("input", () => { eventsRendered = -1; render(); });
for (const id of ["request-filter", "object-filter"]) {
  $(id).addEventListener("change", () => { requestsRendered = -1; render(); });
}
$("source").addEventListener("change", updateForm);
$("playback-mode").addEventListener("change", updateModeStatus);
function startFromControls() {
  // Os clientes automatizados também acionam o botão existente a partir do catálogo.
  if ($("reproducao").hidden || location.hash === "#streaming") location.hash = "reproducao";
  void start();
}
$("start").addEventListener("click", startFromControls);
$("play-overlay").addEventListener("click", startFromControls);
$("stop").addEventListener("click", () => finish("stopped"));
$("export").addEventListener("click", () => {
  if (!current) return;
  const asset = URL.createObjectURL(new Blob([JSON.stringify(current.export(), null, 2)], {type:"application/json"}));
  const link = document.createElement("a");
  link.href = asset;
  link.download = "minicdn-" + current.fields.session_id + ".json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(asset), 1000);
});

function navigate() {
  let target = location.hash.slice(1);
  if (publicDemo && !["", "streaming", "reproducao", "infraestrutura"].includes(target)) {
    history.replaceState(null, "", "#streaming");
    target = "streaming";
  }
  const labSection = target === "laboratorio" || target === "clientes";
  const selected = labSection || ["infraestrutura", "resultados", "arquitetura"].includes(target) ? target : "streaming";
  for (const area of ["streaming","infraestrutura","resultados","arquitetura"]) $(area).hidden = area !== selected;
  const showPlayer = target === "reproducao";
  const showCatalog = selected === "streaming" && !showPlayer;
  if (!showCatalog) catalog.close();
  $("catalog-home").hidden = !showCatalog;
  $("reproducao").hidden = !showPlayer;
  $("reproducao").toggleAttribute("data-cinema", target === "reproducao");
  if (!showPlayer) playerUi?.leave();
  $("environment").hidden = showCatalog;
  if (!showPlayer || $("advanced-drawer").hidden) showTechnicalArea(labSection ? target : null);
  if (selected !== "streaming" || showCatalog) $("catalog-handoff").hidden = true;
  if (target === "laboratorio") {
    $("lab-heading").focus({preventScroll:true});
    window.scrollTo(0,0);
  } else if (["clientes", "infraestrutura", "resultados", "arquitetura"].includes(target)) {
    $($(target).getAttribute("aria-labelledby"))?.focus({preventScroll:true});
    window.scrollTo(0,0);
  } else if (target === "reproducao") {
    if ($("advanced-drawer").hidden) {
      $("playback-heading").focus({preventScroll:true});
      $("reproducao").scrollIntoView({block:"start"});
    } else {
      $("advanced-drawer").scrollIntoView({block:"start"});
    }
  } else if (target === "streaming") {
    $("catalog-home").scrollIntoView({block:"start"});
  }
  for (const link of document.querySelectorAll(".app-nav a")) {
    if (link.hash === "#" + selected) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  if (selected === "infraestrutura") void refreshInfrastructure();
}
document.querySelector(".skip-link").addEventListener("click", event => {
  event.preventDefault();
  $("conteudo").focus();
  $("conteudo").scrollIntoView({block:"start"});
});
window.addEventListener("hashchange", () => {
  navigate();
  if (!view.catalogAt && sources.length && (!$("streaming").hidden || !$("laboratorio").hidden || !$("clientes").hidden)) void refreshCatalog();
});
window.addEventListener("pagehide", () => finish("stopped"));

async function refreshInfrastructure() {
  if (!controllerEnabled || refreshingEdges || $("infraestrutura").hidden || document.hidden) return;
  refreshingEdges = true;
  try {
    const normalWan = wanProfile && !(await control("/api/lab")).wan_experiment;
    await probeBrowser(sources, normalWan);
    renderInfrastructure(await control("/api/edges"), sources);
  } catch {
    markInfrastructureUnavailable();
  } finally {
    refreshingEdges = false;
  }
}

function mountRealClientCounter() {
  if (!controllerEnabled || $("real-client-counter")) return;
  const counter = document.createElement("span");
  counter.id = "real-client-counter";
  counter.className = "real-client-counter";
  counter.title = "Sessões de reprodução reais conectadas";
  counter.innerHTML = `<svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="7" r="3.5"/><path d="M5 21v-2a7 7 0 0 1 14 0v2"/></svg><span>—</span>`;
  document.querySelector(".masthead").append(counter);
  const overlay = counter.cloneNode(true);
  overlay.id = "real-client-counter-video";
  overlay.classList.add("real-client-counter-video");
  $("player-screen").append(overlay);
  const counters = [counter, overlay];
  function updateCount(value, label) {
    for (const node of counters) {
      node.lastElementChild.textContent = value;
      node.setAttribute("aria-label", label);
    }
  }
  let pending = false;
  async function refresh() {
    if (pending || document.visibilityState === "hidden") return;
    pending = true;
    try {
      const result = await control("/api/presence");
      const counts = ["origin", "edge-01", "edge-02"].map(id => result.active?.[id]);
      if (!counts.every(n => Number.isInteger(n) && n >= 0)) throw new Error("Contagem inválida");
      const total = counts.reduce((a,b)=>a+b,0);
      updateCount(String(total), total + " clientes reais conectados");
    } catch {
      updateCount("—", "Contagem indisponível");
    } finally { pending = false; }
  }
  void refresh();
  setInterval(refresh, 5000);
  document.addEventListener("visibilitychange", refresh);
}

async function init() {
  try {
    const response = await publicFetch("/config.json", {credentials:"omit", redirect:"error", signal:AbortSignal.timeout(4000)});
    if (!response.ok) throw new Error("Configuração indisponível");
    const config = await response.json();
    // Direct HTTPS: keep requests on the same public port as the page.
    if (config.public_access === true && location.origin === "https://minicdn.example.invalid") {
      const legacy = "https://minicdn.example.invalid:18443";
      const localPublic = value => typeof value === "string" && value.startsWith(legacy + "/__public/")
        ? location.origin + value.slice(legacy.length) : value;
      config.sources = config.sources.map(source => ({...source, url:localPublic(source.url)}));
      for (const key of ["catalog_origin", "experiment_origin", "experiment_catalog"]) {
        config[key] = localPublic(config[key]);
      }
    }
    publicDemo = config.public_demo === true;
    if (publicDemo) {
      document.body.setAttribute("data-public-demo", "");
      for (const link of document.querySelectorAll(".app-nav a")) {
        if (!["#streaming", "#infraestrutura"].includes(link.hash)) link.remove();
      }
      $("prepare-class").hidden = true;
      $("advanced-nav").hidden = true;
    }
    // new URL normaliza a porta padrão para manter a comparação textual no loader.
    sources = config.sources.map(source => ({...source, url:sourceBase(source.url, config.public_access === true)}));
    catalogOrigin = sourceBase(config.catalog_origin, config.public_access === true);
    wanProfile = config.environment === "wan";
    experimentCatalog = wanProfile ? sourceBase(config.experiment_catalog, config.public_access === true) : null;
    controllerEnabled = config.controller === true;
    config.public_operator = config.public_demo === true && response.headers.get("X-MiniCDN-Operator") === "1";
    document.body.toggleAttribute("data-public-student", config.public_demo === true && !config.public_operator);
    continuousRoutingAvailable = !config.public_access || config.public_demo === true;
    if (config.public_access === true) {
      const notice = document.createElement("p");
      notice.className = "public-access-notice";
      notice.setAttribute("role", "status");
      notice.textContent = config.public_lab ? "Acesso remoto · Laboratório habilitado · Métricas incluem o túnel." :
        publicDemo ? "Mini-CDN · Demonstração pública" :
        "Acesso remoto · Reprodução e Controller disponíveis · Comandos do Runner reservados ao operador.";
      document.querySelector(".masthead").after(notice);
    }
    initLab(config);
    mountRealClientCounter();
    navigate();
    $("source").replaceChildren(...sources.map(source => option(source.label, source.id)),
      option("Seleção automática de servidor", "automatic", !controllerEnabled));
    $("policy").replaceChildren(...Object.entries(policies).filter(([key]) => key !== "manual").map(
      ([key, label]) => option(label, key)));
    configureInfrastructure(config);
    if (controllerEnabled) void refreshInfrastructure();
    if ($("arquitetura").hidden) await refreshCatalog();
  } catch {
    view.catalogError = "Configuração do portal indisponível. Confira o serviço e recarregue a página.";
    renderCatalogStatus();
  }
  updateForm();
}
mountAppNavigation(document.querySelector(".masthead"));
initInfrastructure();
playerUi = mountPlayer($("player-workspace"), video);
if (location.hash === "#arquitetura" || location.hash === "#reproducao") navigate();
init();
setInterval(() => { if (document.visibilityState === "visible" && $("arquitetura").hidden) refreshCatalog(); }, 60000);

setInterval(refreshInfrastructure, 2000);
