
import {browserCachePolicy, getCatalog, mediaPath, observedLoader} from "./network.mjs";
import {continuousBuffer, Session} from "./session.mjs";
import {initLab, openQuick, playbackPermission, reportPlayback, setLabCatalogue, setQuickPlayback} from "./lab.mjs";
import {interventionLabel, interventionMarkers, lineChart} from "./charts.mjs";
import {control, leasePath, policies, probeBrowser, renderDashboard, transfer, verifyRoute} from "./controller.mjs";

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
let current;
let activePlayer;
let controllerEnabled = false;
let choosing = false;
let refreshingEdges = false;
let eventsRendered = 0;
let requestsRendered = 0;
let seriesRendered = "";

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
  if (view.catalogError) {
    const age = view.catalogAt === null ? "" : " Cópia desatualizada de " + clock.format(view.catalogAt) +
      " (" + Math.floor((Date.now() - view.catalogAt) / 1000) + " s atrás).";
    label.textContent = view.catalogError + age;
  } else if (view.catalogAt !== null) {
    label.textContent = view.items.length ? view.items.length + " no catálogo · " + clock.format(view.catalogAt) :
      "Catálogo vazio · " + clock.format(view.catalogAt);
  }
}

let lastCatalogLabState;

async function refreshCatalog() {
  if (!catalogOrigin || view.refreshing) return;
  view.refreshing = true;
  $("refresh").disabled = true;
  try {
    let origin = catalogOrigin;
    if (wanProfile) {
      const lab = await control("/api/lab").then(state => {
        lastCatalogLabState = state;
        return state;
      }).catch(() => lastCatalogLabState);
      if (lab?.active?.prepared_id) return;
      if (lab?.active || lab?.wan_experiment) {
        if (!lab.active?.browser_allowed || lab.active.state !== "running" || !lab.wan_experiment) return;
        origin = experimentCatalog;
      }
    }
    const items = await getCatalog(origin);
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
    $("refresh").disabled = false;
    renderCatalogStatus();
  }
}

function displayCatalog(previous) {
  $("asset").replaceChildren(...(view.items.length ? view.items.map(row => option(row.title, row.id)) :
    [option(view.catalogAt ? "Sem vídeos publicados" : "Aguardando catálogo", "")]));
  if (view.byId.has(previous)) $("asset").value = previous;
  qualitySelect();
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
  $("cache").textContent = s.last_segment_cache_status ?? "—";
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
    ["Hit ratio", format(total.request_hit_percent, "%")], ["Byte hit ratio", format(total.byte_hit_percent, "%")],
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
    renderHistory("requests", current.requests.filter(row => !filter || row.transport === filter), row => {
      const tail = row.path?.split("/").at(-1) ?? "Objeto recusado";
      return (row.representation ? row.representation + "/" : "") + tail + " · " +
        (row.status ?? row.error ?? "—") + (row.cache_status ? " · " + row.cache_status : "") +
        (row.request_id ? " · " + row.request_id : "");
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
    void reportPlayback(session.fields.experiment_id, {session_id: session.fields.session_id,
      source_id: player.route?.edge_id ?? session.fields.selection.source_id, run_id: session.fields.run_id,
      started_utc: session.utc, media_id:session.fields.media_id, media_version:session.fields.media_version,
      requested_quality:session.fields.quality, terminal_status:status,
      metrics: Object.fromEntries(keys.map(k => [k, summary[k]])), series, stalls}).catch(error => {
        if (current === session && !activePlayer) {
          $("player-status").textContent = "Falha ao registrar a sessão no laboratório. Exporte a sessão pelo player. " + error.message;
        }
      });
  }
  $("idle").hidden = false;
  $("player-status").textContent = detail ?? (status === "ended" ? "Reprodução concluída." : "Sessão encerrada.");
  displayCatalog(player.item.id);
  render();
}

function teardown(player) {
  clearTimeout(player.deadline);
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
  $("server-current").textContent = active ? source.label : player ? "Conectando…" : "—";
  const policy = route?.policy ?? "manual";
  $("server-selection").textContent = active
    ? (policy === "manual" ? "Seleção manual" : "Seleção automática · " + policies[policy])
    : player ? "Preparando a sessão." : "Aguardando reprodução.";
  $("server-reason").hidden = !active;
  if (active) $("server-reason").textContent = route?.reason ?? "Fonte escolhida no player.";
  $("server-reassignment").hidden = !active || !player.reassignment;
  if (active && player.reassignment) {
    $("server-reassignment").textContent = "Failover concluído · " + player.reassignment + " → " + source.label;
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
  let experiment, cachePolicy;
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
      });
      source = verifyRoute(route, sources, selected.manifest_path, policy);
    }
    cachePolicy = await browserCachePolicy(source, mode);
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
    run_id: run, session_id: route?.session_id ?? crypto.randomUUID(), media_id: selected.id, media_version: asset.version,
    stream_type: selected.stream_type, selection: {policy: route?.policy ?? "manual", source_id: source.id,
      decision_id: route?.decision_id ?? null, reason: route?.reason ?? null},
    experiment_condition:experiment.condition ?? null,
    quality, clip_seconds:experiment.playback?.play_seconds ?? null, experiment_id: experiment.run, experiment_network_epoch: experiment.network_epoch ?? null, browser_cache_mode_requested: mode, browser_cache_mode: mode, browser_cache_policy: cachePolicy,
    catalog_snapshot_utc: new Date(view.catalogAt).toISOString(),
    catalog_snapshot_stale: view.catalogError !== null, hls_js_version: globalThis.Hls.version,
  }, started);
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
    loader: observedLoader(source.url, asset, row => {
      session.addRequest({...row, source_id: source.id, decision_id: route?.decision_id ?? null});
      if (route && row.failed_request_id) player.failedRequestId = row.failed_request_id;
      if (route && player.samples.length < 24) {
        const sample = transfer(route, row);
        if (sample) player.samples.push(sample);
      }
      if (activePlayer === player && row.error === "experimental-policy-unconfirmed") {
        session.fields.browser_cache_mode = null;
        session.fields.browser_cache_policy = null;
        queueMicrotask(() => {
          if (activePlayer === player) finish("error", "A fonte deixou de confirmar o modo Experimental. Inicie uma nova sessão.");
        });
      }
      if (activePlayer === player) render();
    }, cachePolicy, wanProfile && source.id !== "origin" ? metered ? "run" : "live" : null),
    enableWorker: false, progressive: false, lowLatencyMode: false, maxBufferLength: 6,
    maxMaxBufferLength: 10, backBufferLength: 20, startFragPrefetch: false, startLevel: 0,
    startPosition: reconnect?.position ?? -1,
  });
  const player = {item:selected, source, hls, session, fragment:null, route, reconnect, samples:[], ready:false,
    reassignment:reconnect?.previous ?? null};
  activePlayer = player;
  renderServer(player);
  setQuickPlayback({session:session.fields.session_id,source:source.id});
  $("idle").hidden = true;
  $("player-status").textContent = "Carregando de " + source.label + "…";
  updateForm();
  hls.on(Hls.Events.MANIFEST_PARSED, () => {
    if (activePlayer !== player) return;
    applyQuality(player, session.requested, true);
    if (activePlayer !== player) return;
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
    if (data.details === Hls.ErrorDetails.BUFFER_STALLED_ERROR && !data.fatal && !video.paused && !video.seeking) {
      session.wait(performance.now(), video.currentTime, {corroborated:true});
    }
    if (data.fatal) {
      if (route && route.policy !== "manual" && !reconnect && data.type === Hls.ErrorTypes.NETWORK_ERROR) {
        void failover(player);
      } else finish("error", "Falha ao reproduzir de " + source.label + " (" + data.details + ").");
    }
  });
  player.deadline = setTimeout(() => {
    if (activePlayer === player && !player.ready && !player.failing) finish("error", "Tempo para iniciar esgotado.");
  }, 20000);
  player.interval = setInterval(() => { collect(player); render(); }, 120);
  if (route) {
    const pulse = async () => {
      try {
        await control(leasePath(route, "/heartbeat"), "POST", {
          state: !player.ready ? "starting" : video.paused ? "paused" : "active",
        });
        await sendSamples(player);
        if (route.policy !== "manual") await probeBrowser(sources, wanProfile && !session.fields.experiment_id);
      } catch {
        session.event("controller_telemetry_unavailable");
      }
    };
    void pulse();
    player.pulse = setInterval(pulse, route.heartbeat_s * 1000);
  }
  bindFrames(player);
  hls.attachMedia(video);
  hls.loadSource(source.url + selected.manifest_path);
  render();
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
    startPlayer(player.item, source, player.session, route, {position, started, previous:player.source.label}, cachePolicy);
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
  renderServer(activePlayer);
  activePlayer.session.playing(performance.now());
  $("player-status").textContent = "Reproduzindo.";
});
video.addEventListener("pause", () => {
  if (activePlayer && !activePlayer.failing && !video.ended && !video.seeking) {
    activePlayer.session.suspend("paused", performance.now());
    $("player-status").textContent = "Em pausa.";
  }
});
window.addEventListener("lab-playback-ended", event => {
  if (activePlayer?.session.fields.experiment_id === event.detail) {
    finish("stopped", "A janela de demanda terminou.");
  }
});
video.addEventListener("seeking", () => activePlayer?.session.suspend("seeking", performance.now()));
video.addEventListener("seeked", () => {
  if (!activePlayer) return;
  activePlayer.session.event("seeked");
  if (!video.paused && video.readyState >= 3) activePlayer.session.playing(performance.now());
});
for (const type of ["waiting", "stalled"]) {
  video.addEventListener(type, () => {
    if (activePlayer && !video.paused && !video.seeking && !video.ended) activePlayer.session.wait(performance.now(), video.currentTime);
  });
}
video.addEventListener("timeupdate", () => {
  const limit = activePlayer?.session.fields.clip_seconds;
  if (limit && video.currentTime >= limit) finish("ended", "Recorte do experimento concluído.");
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
window.addEventListener("lab-prepare-player", ({detail}) => {
  if (activePlayer || choosing || !view.byId.has(detail.media)) return;
  $("asset").value = detail.media;
  qualitySelect();
  $("source").value = detail.edge;
  $("quality").value = detail.quality;
  $("playback-mode").value = "experimental";
  updateForm();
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
$("request-filter").addEventListener("change", () => { requestsRendered = -1; render(); });
$("source").addEventListener("change", updateForm);
$("playback-mode").addEventListener("change", updateModeStatus);
$("start").addEventListener("click", start);
$("play-overlay").addEventListener("click", start);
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
  const target = location.hash.slice(1);
  const selected = ["infraestrutura", "resultados", "arquitetura"].includes(target) ? target : "streaming";
  for (const area of ["streaming","infraestrutura","resultados","arquitetura"]) $(area).hidden = area !== selected;
  if (selected !== "streaming") $("advanced-drawer").hidden = true;
  if (target === "laboratorio") openQuick("advanced");
  else if (target === "clientes") openQuick("advanced");
  for (const link of document.querySelectorAll("nav a")) {
    if (link.hash === "#" + selected) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  if (selected === "infraestrutura") void refreshInfrastructure();
}
window.addEventListener("hashchange", () => {
  navigate();
  if (!view.catalogAt && sources.length && !$("streaming").hidden) void refreshCatalog();
});
window.addEventListener("pagehide", () => finish("stopped"));

async function refreshInfrastructure() {
  if (!controllerEnabled || refreshingEdges || $("infraestrutura").hidden || document.hidden) return;
  refreshingEdges = true;
  try {
    const normalWan = wanProfile && !(await control("/api/lab")).wan_experiment;
    await probeBrowser(sources, normalWan);
    renderDashboard(await control("/api/edges"), sources);
  } catch {
    $("infra-status").textContent = "Controller local indisponível. As medições anteriores podem estar vencidas.";
  } finally {
    refreshingEdges = false;
  }
}

async function init() {
  try {
    const response = await fetch("/config.json", {credentials:"omit", redirect:"error", signal:AbortSignal.timeout(4000)});
    if (!response.ok) throw new Error("Configuração indisponível");
    const config = await response.json();
    // new URL normaliza a porta padrão para manter a comparação textual no loader.
    sources = config.sources.map(source => ({...source, url:new URL(source.url).origin}));
    catalogOrigin = new URL(config.catalog_origin).origin;
    wanProfile = config.environment === "wan";
    experimentCatalog = wanProfile ? new URL(config.experiment_catalog).origin : null;
    controllerEnabled = config.controller === true;
    initLab(config);
    navigate();
    $("source").replaceChildren(...sources.map(source => option(source.label, source.id)),
      option("Seleção automática de servidor", "automatic", !controllerEnabled));
    $("policy").replaceChildren(...Object.entries(policies).filter(([key]) => key !== "manual").map(
      ([key, label]) => option(label, key)));
    if (!controllerEnabled) $("infra-status").textContent = "Inicie o perfil local do Controller para ver as medições.";
    else void refreshInfrastructure();
    if ($("arquitetura").hidden) await refreshCatalog();
  } catch {
    view.catalogError = "Configuração do portal indisponível. Confira o serviço e recarregue a página.";
    renderCatalogStatus();
  }
  updateForm();
}
if (location.hash === "#arquitetura") navigate();
init();
setInterval(() => { if (document.visibilityState === "visible" && $("arquitetura").hidden) refreshCatalog(); }, 60000);

setInterval(refreshInfrastructure, 2000);
