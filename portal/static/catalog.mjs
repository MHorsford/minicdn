const searchKey = text => text.normalize("NFD").replace(/\p{M}/gu, "").toLocaleLowerCase("pt-BR");

export function filterPublications(items, query) {
  const term = searchKey(query.trim());
  return items.filter(item => searchKey(item.title).includes(term));
}

export function catalogDuration(seconds) {
  if (!Number.isFinite(seconds) || seconds <= 0) return "";
  const total = Math.max(1, Math.round(seconds));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor(total / 60) % 60;
  const tail = String(total % 60).padStart(2, "0");
  return hours ? hours + ":" + String(minutes).padStart(2, "0") + ":" + tail : minutes + ":" + tail;
}

function qualityName(quality) {
  if (quality?.profile) return quality.profile;
  return quality?.height > 0 ? quality.height + "p" : "";
}

function dimensions(quality) {
  return quality?.width > 0 && quality?.height > 0 ? quality.width + " × " + quality.height : "";
}

function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text) element.textContent = text;
  return element;
}

function coverTone(item) {
  return item ? Number.parseInt(item.id.slice(-2), 16) % 4 : 0;
}

export function publicationCover(item, origin) {
  const manifest = item?.manifest_path;
  const path = item?.thumbnail_path;
  if (!origin || typeof manifest !== "string" || typeof path !== "string") return null;
  const root = manifest.slice(0, manifest.lastIndexOf("/") + 1);
  if (!/^\/videos\/[a-f0-9]{32}\/[a-f0-9]{32}\/$/.test(root) ||
      !path.startsWith(root) || !/^cover\.jpg\?v=[a-f0-9]{1,16}$/.test(path.slice(root.length))) return null;
  return origin + path;
}

export function paintPublicationArt(art, item, origin, lazy = false) {
  art.dataset.tone = coverTone(item);
  const src = publicationCover(item, origin);
  const previous = art.querySelector(".catalog-cover-image");
  if (previous?.getAttribute("src") === src) return;
  previous?.remove();
  art.removeAttribute("data-cover-loaded");
  if (!src) return;
  const image = node("img", "catalog-cover-image");
  image.alt = "";
  image.decoding = "async";
  if (lazy) image.loading = "lazy";
  image.addEventListener("load", () => {
    if (image.parentNode === art && image.naturalWidth > 0) art.setAttribute("data-cover-loaded", "");
  }, {once: true});
  image.addEventListener("error", () => {
    if (image.parentNode !== art) return;
    art.removeAttribute("data-cover-loaded");
    image.remove();
  }, {once: true});
  art.append(image);
  image.src = src;
}

export function mountCatalog(root, onWatch, getOrigin = () => null) {
  const find = id => root.querySelector("#" + id);
  const heroTitle = find("featured-title");
  const heroArt = find("featured-art");
  const heroMeta = find("featured-meta");
  const heroState = find("featured-state");
  const libraryStatus = find("catalog-home-status");
  const search = find("catalog-search");
  const list = find("catalog-items");
  const queryStatus = find("catalog-results");
  const dialog = find("publication-detail");
  let items = [];
  let signature = "";
  let featured = 0;
  let dialogItem;
  let dialogTrigger;
  let timer;
  let hovered = false;
  let previousArt;
  const hero = heroArt.parentElement;
  const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");

  function schedule() {
    clearTimeout(timer);
    if (items.length < 2 || root.hidden || document.hidden || reducedMotion.matches ||
        hovered || hero.contains(document.activeElement) || dialog.open) return;
    timer = setTimeout(() => advance(1), 8000);
  }

  function feature() {
    const item = items[featured];
    const content = Boolean(item);
    heroArt.parentElement.toggleAttribute("data-feature-empty", !content);
    heroTitle.textContent = item?.title || "Biblioteca de vídeos";
    heroTitle.toggleAttribute("data-long-title", heroTitle.textContent.length > 60);
    paintPublicationArt(heroArt, item, getOrigin());
    heroState.hidden = content;
    find("featured-kicker").hidden = !content;
    find("featured-actions").hidden = !content;
    find("featured-navigation").hidden = items.length < 2;
    find("featured-position").textContent = content ? (featured + 1) + " / " + items.length : "";
    const duration = catalogDuration(item?.duration_seconds);
    const qualities = item?.qualities.map(qualityName).filter(Boolean).join(" · ");
    heroMeta.textContent = [duration, qualities || (content ? "Qualidade fixa" : "")].filter(Boolean).join("  •  ");
    heroMeta.hidden = !heroMeta.textContent;
  }

  function row(label, value) {
    const entry = node("div");
    entry.append(node("dt", "", label), node("dd", "", value));
    return entry;
  }

  function showMetadata(item) {
    const duration = catalogDuration(item.duration_seconds);
    const facts = [row("Formato", item.stream_type === "adaptive" ? "HLS adaptativo" : "HLS fixo")];
    if (duration) facts.push(row("Duração", duration));
    if (Number.isFinite(item.segment_seconds) && item.segment_seconds > 0) {
      facts.push(row("Duração-alvo do segmento", item.segment_seconds + " s"));
    }
    find("publication-title").textContent = item.title;
    paintPublicationArt(find("publication-art"), item, getOrigin());
    find("publication-metadata").replaceChildren(...facts);
    const qualities = item.qualities.flatMap(quality => {
      const text = [quality?.profile || (dimensions(quality) ? "" : qualityName(quality)), dimensions(quality)]
        .filter(Boolean).join(" · ");
      return text ? [node("li", "", text)] : [];
    });
    find("publication-qualities").replaceChildren(...qualities);
    find("publication-qualities").hidden = qualities.length === 0;
  }

  function showDetails(item, trigger) {
    dialogItem = item;
    dialogTrigger = trigger;
    showMetadata(item);
    dialog.showModal();
    schedule();
  }

  function tile(item) {
    const entry = node("li", "catalog-tile");
    entry.dataset.publication = item.id;
    const watch = node("button", "catalog-poster");
    const duration = catalogDuration(item.duration_seconds);
    watch.type = "button";
    watch.dataset.catalogAction = "watch";
    watch.setAttribute("aria-label", "Assistir " + item.title + (duration ? ", duração " + duration : ""));
    watch.addEventListener("click", () => onWatch(item.id));
    const art = node("span", "catalog-art");
    paintPublicationArt(art, item, getOrigin(), true);
    art.setAttribute("aria-hidden", "true");
    art.append(node("span", "catalog-art-mark"));
    if (duration) art.append(node("span", "catalog-duration", duration));
    watch.append(art);
    const title = node("h3", "", item.title);
    const details = node("button", "catalog-tile-details", "Detalhes");
    details.type = "button";
    details.dataset.catalogAction = "details";
    details.setAttribute("aria-label", "Detalhes de " + item.title);
    details.title = "Detalhes";
    details.setAttribute("aria-haspopup", "dialog");
    details.addEventListener("click", () => showDetails(item, details));
    entry.append(watch, title, details);
    return entry;
  }

  function renderLibrary() {
    const focused = document.activeElement;
    const focusTarget = list.contains(focused) && {
      id: focused.closest("[data-publication]").dataset.publication,
      action: focused.dataset.catalogAction,
    };
    const visible = filterPublications(items, search.value);
    list.replaceChildren(...visible.map(tile));
    const searching = Boolean(search.value.trim());
    queryStatus.hidden = !searching;
    queryStatus.textContent = visible.length ? visible.length + (visible.length === 1 ? " vídeo encontrado" : " vídeos encontrados")
      : "Nenhum título corresponde à pesquisa.";
    if (focusTarget) {
      const replacement = list.querySelector('[data-publication="' + focusTarget.id + '"] [data-catalog-action="' +
        focusTarget.action + '"]');
      (replacement ?? (items.length ? search : find("catalog-refresh"))).focus({preventScroll:true});
    }
  }

  function close() {
    if (dialog.open) dialog.close();
  }

  function update(next, state, message) {
    libraryStatus.dataset.state = state;
    libraryStatus.textContent = state === "neutral" && next.length
      ? next.length + (next.length === 1 ? " vídeo publicado" : " vídeos publicados")
      : message;
    heroState.textContent = state === "error" ? "O catálogo está indisponível. Tente atualizá-lo."
      : state === "empty" ? "As publicações aparecem aqui quando estiverem disponíveis."
      : "Aguardando o catálogo de publicações.";

    const nextSignature = JSON.stringify(next);
    if (nextSignature === signature) return;
    const featuredId = items[featured]?.id;
    items = next;
    signature = nextSignature;
    featured = Math.max(0, items.findIndex(item => item.id === featuredId));
    find("catalog-search-label").hidden = items.length === 0;
    if (!items.length) search.value = "";
    feature();
    schedule();
    renderLibrary();
    if (!dialog.open) return;
    const latest = items.find(item => item.id === dialogItem?.id);
    if (latest) {
      if (dialogTrigger.dataset.catalogAction) {
        dialogTrigger = list.querySelector('[data-publication="' + latest.id + '"] [data-catalog-action="details"]') ?? search;
      }
      dialogItem = latest;
      showMetadata(latest);
    } else {
      dialogTrigger = items.length ? search : find("catalog-refresh");
      close();
    }
  }

  function advance(offset) {
    if (items.length < 2) return;
    previousArt?.remove();
    if (!reducedMotion.matches) {
      const outgoing = heroArt.cloneNode(true);
      outgoing.removeAttribute("id");
      previousArt = outgoing;
      heroArt.after(outgoing);
      outgoing.animate([{opacity: 1}, {opacity: 0}], {duration: 600, easing: "ease-in-out"})
        .finished.then(() => outgoing.remove(), () => outgoing.remove());
    }
    featured = (featured + offset + items.length) % items.length;
    feature();
    schedule();
  }

  find("featured-previous").addEventListener("click", () => advance(-1));
  find("featured-next").addEventListener("click", () => advance(1));
  find("featured-watch").addEventListener("click", () => onWatch(items[featured].id));
  find("featured-details").addEventListener("click", event => showDetails(items[featured], event.currentTarget));
  find("publication-watch").addEventListener("click", () => {
    const id = dialogItem.id;
    close();
    onWatch(id);
  });
  dialog.addEventListener("close", () => {
    if (dialogTrigger?.getClientRects().length) dialogTrigger.focus({preventScroll:true});
    dialogTrigger = null;
    dialogItem = null;
    schedule();
  });
  hero.addEventListener("pointerenter", event => {
    if (event.pointerType === "touch") return;
    hovered = true;
    schedule();
  });
  hero.addEventListener("pointerleave", () => { hovered = false; schedule(); });
  hero.addEventListener("focusin", schedule);
  hero.addEventListener("focusout", event => {
    if (!hero.contains(event.relatedTarget)) {
      queueMicrotask(schedule);
    }
  });
  document.addEventListener("visibilitychange", schedule);
  reducedMotion.addEventListener("change", schedule);
  new MutationObserver(() => {
    if (root.hidden) {
      hovered = false;
      previousArt?.remove();
    }
    schedule();
  }).observe(root, {attributes: true, attributeFilter: ["hidden"]});
  search.addEventListener("input", renderLibrary);
  return {update, close};
}
