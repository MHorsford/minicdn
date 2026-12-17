import { mountFloatingPanels } from "./floating-panels.mjs";

const idleMs = 3000;

export function playerTime(seconds) {
  if (!Number.isFinite(seconds) || seconds < 0) return "—";
  const whole = Math.floor(seconds);
  const hours = Math.floor(whole / 3600);
  const minutes = Math.floor(whole / 60) % 60;
  const tail = String(whole % 60).padStart(2, "0");
  return hours ? hours + ":" + String(minutes).padStart(2, "0") + ":" + tail : minutes + ":" + tail;
}

export function bufferedSpans(ranges, duration) {
  if (!Number.isFinite(duration) || duration <= 0) return [];
  const spans = [];
  for (let i = 0; i < ranges.length; i++) {
    const start = Math.max(0, ranges.start(i));
    const end = Math.min(duration, ranges.end(i));
    if (end > start) spans.push([100 * start / duration, 100 * (end - start) / duration]);
  }
  return spans;
}

/* Esta superfície lê o mesmo vídeo usado pela sessão e delega ações de mídia ao navegador. */
export function mountPlayer(root, video) {
  const find = id => root.querySelector("#" + id);
  const screen = find("player-screen");
  const chrome = find("player-chrome");
  const dock = find("player-dock");
  const toggles = [...root.querySelectorAll("[data-player-pane]")];
  const panes = [...dock.querySelectorAll(".player-pane")];
  const refreshPanels = mountFloatingPanels(dock);
  const quality = find("quality");
  const qualityAccess = find("player-quality");
  const native = find("player-native");
  const seek = find("player-seek");
  const volume = find("player-volume");
  const fullscreen = find("player-fullscreen");
  const feedback = find("player-feedback");
  const buffering = find("player-buffering");
  const supportsFullscreen = Boolean(document.fullscreenEnabled && root.requestFullscreen);
  const supportsNativeFullscreen = typeof video.webkitEnterFullscreen === "function";
  let active = false;
  let choosing = false;
  let locked = false;
  let autoConfig = true;
  let clearAfter;
  let scrubbing = false;
  let bufferKey;
  let volumeOnDevice = false;

  function showMessage(text) {
    feedback.textContent = text;
    feedback.hidden = !text;
  }

  function showPane(id, open) {
    const pane = find(id);
    pane.hidden = !open;
    const button = toggles.find(toggle => toggle.dataset.playerPane === id);
    button.setAttribute("aria-expanded", String(open));
    if (id === "player-config") qualityAccess.setAttribute("aria-expanded", String(open));
    dock.hidden = panes.every(item => item.hidden);
    if (open) refreshPanels();
    return pane;
  }

  function closePane(id) {
    if (id === "player-config") autoConfig = false;
    showPane(id, false);
    reveal();
    toggles.find(button => button.dataset.playerPane === id).focus({preventScroll:true});
  }

  for (const button of toggles) {
    button.addEventListener("click", () => {
      const {playerPane:id} = button.dataset;
      if (!find(id).hidden) {
        closePane(id);
        return;
      }
      if (id === "player-config") autoConfig = false;
      showPane(id, true).focus({preventScroll:true});
    });
  }
  for (const button of dock.querySelectorAll("[data-player-close]")) {
    button.addEventListener("click", () => closePane(button.dataset.playerClose));
  }
  dock.addEventListener("keydown", event => {
    if (event.key !== "Escape" || document.fullscreenElement) return;
    const pane = event.target.closest(".player-pane");
    if (!pane) return;
    event.preventDefault();
    closePane(pane.id);
  });

  const stats = find("player-metrics");
  const statsViews = [...stats.querySelectorAll("[data-stats-view]")];
  for (const button of statsViews) {
    button.addEventListener("click", () => {
      const view = button.dataset.statsView;
      for (const choice of statsViews) choice.setAttribute("aria-pressed", String(choice === button));
      stats.querySelector("[data-stats-content]").hidden = view === "history";
      for (const detail of stats.querySelectorAll("[data-stats-detail]")) detail.hidden = view !== "detail";
      find("player-diagnostics").hidden = view !== "history";
      stats.querySelector(".float-panel-body").scrollTop = 0;
      refreshPanels();
    });
  }

  function syncQuality() {
    const label = quality.value === "auto" ? "ABR" : quality.value === "fixed" ? "Fixa" : quality.value || "Qualidade";
    find("player-quality-label").textContent = label;
    qualityAccess.setAttribute("aria-label", "Qualidade HLS · " + label);
  }
  quality.addEventListener("change", syncQuality);
  qualityAccess.addEventListener("click", () => {
    autoConfig = false;
    const pane = showPane("player-config", true);
    if (quality.disabled) {
      pane.focus({preventScroll:true});
      return;
    }
    quality.focus({preventScroll:true});
    const bottomSpace = pane.getBoundingClientRect().bottom - quality.getBoundingClientRect().bottom;
    if (bottomSpace < 12) pane.scrollTop += 12 - bottomSpace;
  });

  const sessionStatus = find("player-status");
  const routineStatuses = new Set(["Aguardando seleção.", "Seleção pronta para conferência.", "Reproduzindo.", "Em pausa."]);
  function syncSessionNotice() {
    sessionStatus.classList.toggle("player-sr-only", routineStatuses.has(sessionStatus.textContent));
  }
  new MutationObserver(syncSessionNotice).observe(sessionStatus, {childList:true, subtree:true, characterData:true});
  syncSessionNotice();

  const hasDuration = () => Number.isFinite(video.duration) && video.duration > 0;
  const customActive = () => active && !locked && !video.controls;
  const canSeek = () => customActive() && hasDuration() && video.seekable.length > 0;
  const canUseNativeFullscreen = () => active && !locked && Boolean(video.webkitSupportsFullscreen);

  function syncTimeline() {
    const position = scrubbing ? Number(seek.value) : video.currentTime;
    const current = active ? playerTime(position) : "—";
    const total = active && hasDuration() ? playerTime(video.duration) : "—";
    seek.disabled = !canSeek();
    if (!scrubbing) {
      seek.max = hasDuration() ? video.duration : 1;
      seek.value = hasDuration() ? position : 0;
    }
    find("player-elapsed").textContent = current;
    find("player-duration").textContent = total;
    seek.setAttribute("aria-valuetext", current + " de " + total);
    const played = hasDuration() ? Math.min(100, Math.max(0, 100 * position / video.duration)) : 0;
    find("player-played").style.width = played + "%";
    const spans = bufferedSpans(video.buffered, video.duration);
    const key = JSON.stringify(spans);
    if (key === bufferKey) return;
    bufferKey = key;
    find("player-buffer-ranges").replaceChildren(...spans.map(([left, width]) => {
      const span = document.createElement("span");
      span.style.left = left + "%";
      span.style.width = width + "%";
      return span;
    }));
  }

  function syncTransport() {
    const pause = find("player-pause");
    const mute = find("player-mute");
    const useNative = video.controls;
    find("player-transport").hidden = !customActive();
    find("player-timeline").hidden = !customActive();
    pause.disabled = !customActive() || video.readyState < 1 || video.ended;
    pause.querySelector('[data-icon="play"]').hidden = !video.paused;
    pause.querySelector('[data-icon="pause"]').hidden = video.paused;
    pause.title = video.paused ? "Retomar reprodução" : "Pausar";
    pause.setAttribute("aria-label", pause.title);
    mute.querySelector('[data-icon="volume"]').hidden = video.muted;
    mute.querySelector('[data-icon="mute"]').hidden = !video.muted;
    mute.title = video.muted ? "Ativar som" : "Silenciar";
    mute.setAttribute("aria-label", mute.title);
    volume.value = video.muted ? 0 : video.volume;
    volume.hidden = volumeOnDevice;
    native.checked = useNative;
    native.disabled = locked;
    buffering.hidden = !(active && !video.paused && !video.ended && !video.seeking && video.readyState < 3);
    syncTimeline();
  }

  function canHideChrome() {
    const focus = document.activeElement;
    return active && !video.paused && !video.ended && !video.seeking && buffering.hidden &&
      !((focus === screen || chrome.contains(focus)) && focus.matches(":focus-visible"));
  }

  function reveal() {
    clearTimeout(clearAfter);
    screen.classList.remove("player-chrome-hidden");
    chrome.inert = false;
    if (!canHideChrome()) return;
    clearAfter = setTimeout(() => {
      if (!canHideChrome()) return;
      screen.classList.add("player-chrome-hidden");
      chrome.inert = true;
    }, idleMs);
  }

  function syncFullscreen() {
    const expanded = document.fullscreenElement === root || video.webkitDisplayingFullscreen;
    const label = expanded ? "Sair da tela cheia" : "Tela cheia";
    find("player-fullscreen-label").textContent = label;
    fullscreen.setAttribute("aria-label", label);
    fullscreen.title = label;
    fullscreen.setAttribute("aria-pressed", String(Boolean(expanded)));
    fullscreen.hidden = !supportsFullscreen && !supportsNativeFullscreen;
    fullscreen.disabled = !expanded && !supportsFullscreen && !canUseNativeFullscreen();
  }

  async function leaveFullscreen() {
    try {
      if (document.fullscreenElement === root) await document.exitFullscreen();
      else if (video.webkitDisplayingFullscreen) video.webkitExitFullscreen();
    } catch {
      showMessage("O navegador não conseguiu sair da tela cheia.");
    }
  }

  fullscreen.addEventListener("click", async () => {
    showMessage("");
    try {
      if (document.fullscreenElement === root || video.webkitDisplayingFullscreen) await leaveFullscreen();
      else if (supportsFullscreen) await root.requestFullscreen();
      else if (canUseNativeFullscreen()) video.webkitEnterFullscreen();
    } catch {
      showMessage("A tela cheia está indisponível neste contexto.");
    }
  });
  document.addEventListener("fullscreenchange", () => { syncFullscreen(); reveal(); });
  for (const event of ["webkitbeginfullscreen", "webkitendfullscreen", "loadedmetadata"]) {
    video.addEventListener(event, syncFullscreen);
  }

  find("player-pause").addEventListener("click", async () => {
    if (!customActive() || video.readyState < 1 || video.ended) return;
    if (!video.paused) video.pause();
    else {
      try {
        await video.play();
        showMessage("");
      } catch {
        showMessage("O navegador não conseguiu retomar o vídeo.");
      }
    }
  });
  find("player-mute").addEventListener("click", () => {
    if (customActive()) video.muted = !video.muted;
  });
  volume.addEventListener("input", () => {
    if (!customActive()) return;
    const requested = Number(volume.value);
    try { video.volume = requested; } catch { /* Alguns navegadores usam volume do dispositivo. */ }
    if (Math.abs(video.volume - requested) > .01) {
      volumeOnDevice = true;
      showMessage("Ajuste o volume pelos controles do dispositivo.");
      syncTransport();
    } else {
      video.muted = false;
    }
  });
  seek.addEventListener("input", () => { scrubbing = true; syncTimeline(); });
  seek.addEventListener("change", () => {
    const position = Number(seek.value);
    scrubbing = false;
    if (canSeek()) video.currentTime = position;
    syncTimeline();
  });
  for (const event of ["blur", "pointercancel"]) seek.addEventListener(event, () => {
    scrubbing = false;
    syncTimeline();
  });
  native.addEventListener("change", () => {
    if (!locked) video.controls = native.checked;
    syncTransport();
    reveal();
  });

  screen.addEventListener("pointermove", reveal);
  screen.addEventListener("pointerdown", reveal);
  screen.addEventListener("focusin", reveal);
  screen.addEventListener("focusout", reveal);
  screen.addEventListener("keydown", reveal);

  const transportEvents = [
    "loadedmetadata", "durationchange", "progress", "timeupdate", "volumechange",
    "playing", "pause", "waiting", "stalled", "seeking", "seeked", "ended", "emptied", "canplay",
  ];
  for (const event of transportEvents) video.addEventListener(event, () => {
    syncTransport();
    if (["playing", "pause", "waiting", "seeking", "seeked", "ended", "emptied", "canplay"].includes(event)) reveal();
  });
  video.addEventListener("playing", () => {
    if (!active || !autoConfig) return;
    const config = find("player-config");
    if (!config.contains(document.activeElement) || document.activeElement === find("start")) {
      if (document.activeElement === find("start")) screen.focus({preventScroll:true});
      showPane("player-config", false);
    }
    autoConfig = false;
  });

  // O HTML mantém a alternativa nativa até o término da montagem desta superfície.
  video.controls = false;
  syncFullscreen();

  return {
    updateForm(form) {
      if (active && !form.active) {
        autoConfig = true;
        scrubbing = false;
        showPane("player-config", true);
        showMessage("");
      }
      if (choosing || form.choosing || active !== form.active) find("catalog-handoff").hidden = true;
      active = form.active;
      choosing = form.choosing;
      locked = form.locked;
      root.toggleAttribute("data-active", active);
      const title = form.title || "Streaming";
      const heading = find("playback-heading");
      if (heading.textContent !== title) heading.textContent = title;
      find("player-idle-label").textContent = form.choosing ? "Preparando a sessão…"
        : form.selected ? "Revise a configuração da sessão" : "Selecione uma publicação";
      if (!active && !form.choosing &&
          ["Aguardando seleção.", "Seleção pronta para conferência."].includes(sessionStatus.textContent)) {
        sessionStatus.textContent = form.selected ? "Seleção pronta para conferência." : "Aguardando seleção.";
      }
      find("player-w2-lock").hidden = !locked;
      syncQuality();
      syncTransport();
      syncFullscreen();
      reveal();
    },
    leave() {
      clearTimeout(clearAfter);
      void leaveFullscreen();
    },
  };
}
