const form = document.querySelector("#upload");
const uploadProgress = document.querySelector("#upload-progress");
const uploadStatus = document.querySelector("#upload-status");
const library = document.querySelector("#library");
const libraryStatus = document.querySelector("#library-status");
const video = document.querySelector("#player");
const playerStatus = document.querySelector("#player-status");
let driver;
let playingId;
let lastCatalog;
let refreshVersion = 0;
let requestActive = false;

const states = {
  recebido: "Recebendo upload", aguardando: "Aguardando conversão",
  processando: "Convertendo", publicando: "Publicando", publicado: "Publicado", falhou: "Falhou",
};
const numbers = new Intl.NumberFormat("pt-BR", {maximumFractionDigits: 1});
const date = new Intl.DateTimeFormat("pt-BR", {dateStyle: "short", timeStyle: "short"});

function element(tag, text, parent) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  parent.append(node);
  return node;
}

function action(label, parent, callback) {
  const button = element("button", label, parent);
  button.type = "button";
  button.addEventListener("click", callback);
}

function resetPlayer() {
  driver?.destroy();
  driver = null;
  playingId = null;
  video.removeAttribute("src");
  video.load();
}

function play(media) {
  resetPlayer();
  playingId = media.id;
  playerStatus.textContent = "Use o controle para iniciar a reprodução.";
  document.querySelector("#player-title").textContent = media.title;
  const section = document.querySelector("#player-section");
  section.hidden = false;
  if (video.canPlayType("application/vnd.apple.mpegurl")) {
    video.src = media.hls_url;
  } else if (window.Hls?.isSupported()) {
    driver = new Hls();
    driver.on(Hls.Events.ERROR, (_event, data) => {
      if (data.fatal) playerStatus.textContent = "Erro de reprodução. Verifique se o Origin está disponível e tente novamente.";
    });
    driver.loadSource(media.hls_url);
    driver.attachMedia(video);
  } else {
    playerStatus.textContent = "Este navegador precisa de suporte a HLS nativo ou Media Source Extensions.";
  }
  video.focus();
}

video.addEventListener("playing", () => { playerStatus.textContent = "Reproduzindo."; });
video.addEventListener("error", () => {
  if (playingId) playerStatus.textContent = "Falha no player. Verifique a URL do Origin.";
});

async function remove(media) {
  if (!window.confirm("Remover este vídeo e sua versão HLS do Origin?")) return;
  try {
    const response = await fetch("/api/media/" + media.id, {
      method: "DELETE", headers: {"X-MiniCDN-Action": "1"},
    });
    if (!response.ok) throw new Error((await response.json()).detail);
    if (playingId === media.id) {
      resetPlayer();
      document.querySelector("#player-section").hidden = true;
    }
    await refresh();
  } catch (error) {
    libraryStatus.textContent = error.message;
  }
}

function showMedia(media) {
  const card = element("article", "", library);
  element("h3", media.title || "Upload em andamento", card);
  element("p", states[media.status] + " · " + date.format(new Date(media.created_at)), card);
  if (media.status === "processando") {
    const progress = element("progress", "", card);
    progress.setAttribute("aria-label", "Progresso da conversão");
    if (media.duration > 0 && media.progress_seconds !== null) {
      progress.max = media.duration;
      progress.value = Math.min(media.progress_seconds, media.duration);
      element("p", numbers.format(media.progress_seconds) + " s processados", card);
    }
  }
  if (media.active_profile && media.status === "processando") {
    element("p", "Representação " + media.variant_number + " de " + media.variant_total +
      " · " + media.active_profile + " · " + numbers.format(media.variant_seconds) + " s", card);
  }
  if (media.error) element("p", media.error, card);
  if (media.status === "publicado") {
    const summary = [
      numbers.format(media.duration) + " s", media.width + " × " + media.height,
      numbers.format(media.bitrate / 1000) + " kb/s efetivos",
      numbers.format(media.bytes / 1024) + " KiB", media.segments + " segmentos",
    ];
    element("p", summary.join(" · "), card);
    if (media.qualities) {
      element("p", "Adaptativo · " + media.qualities.map(quality =>
        quality.profile + " (" + quality.width + " × " + quality.height + ")").join(", "), card);
    }
    const url = element("input", "", card);
    url.className = "url";
    url.readOnly = true;
    url.value = media.hls_url;
    url.setAttribute("aria-label", "URL HLS de " + media.title);
    const actions = element("div", "", card);
    actions.className = "actions";
    action("Abrir player", actions, () => play(media));
    action("Copiar URL", actions, async () => {
      try {
        await navigator.clipboard.writeText(url.value);
        libraryStatus.textContent = "URL copiada.";
      } catch {
        url.select();
        libraryStatus.textContent = "Use Ctrl+C para copiar a URL selecionada.";
      }
    });
    action("Remover", actions, () => remove(media));
  } else if (media.status === "falhou") {
    action("Remover", card, () => remove(media));
  }
}

async function refresh() {
  const current = ++refreshVersion;
  requestActive = true;
  try {
    const response = await fetch("/api/media");
    if (!response.ok) throw new Error("Biblioteca indisponível. Verifique o serviço ou recarregue o painel.");
    const contents = await response.text();
    if (current !== refreshVersion || contents === lastCatalog) return;
    const data = JSON.parse(contents);
    const focused = document.activeElement;
    if (focused instanceof HTMLInputElement && library.contains(focused)) return;
    library.replaceChildren();
    data.forEach(showMedia);
    libraryStatus.textContent = data.length ? "" : "Ainda não há vídeos na biblioteca.";
    lastCatalog = contents;
  } catch (error) {
    if (current === refreshVersion) libraryStatus.textContent = error.message;
  } finally {
    if (current === refreshVersion) requestActive = false;
  }
}

form.addEventListener("submit", event => {
  event.preventDefault();
  const submit = form.querySelector("button");
  const request = new XMLHttpRequest();
  request.open("POST", "/api/media");
  request.setRequestHeader("X-MiniCDN-Action", "1");
  request.responseType = "json";
  submit.disabled = true;
  uploadProgress.hidden = false;
  uploadProgress.removeAttribute("value");
  uploadStatus.textContent = "Enviando arquivo…";
  request.upload.addEventListener("progress", event => {
    if (event.lengthComputable) uploadProgress.value = event.loaded / event.total;
  });
  request.addEventListener("load", () => {
    if (request.status === 202) {
      form.reset();
      uploadStatus.textContent = "Upload aceito. Acompanhe a conversão na biblioteca.";
      refresh();
    } else {
      uploadStatus.textContent = request.response?.detail || "Falha no envio. Tente novamente.";
    }
  });
  request.addEventListener("error", () => { uploadStatus.textContent = "Conexão interrompida durante o envio."; });
  request.addEventListener("loadend", () => {
    submit.disabled = false;
    uploadProgress.hidden = true;
  });
  request.send(new FormData(form));
});

refresh();
setInterval(() => { if (!requestActive) refresh(); }, 1500);
