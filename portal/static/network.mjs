import {objectPath, publicFetch, publicOptions} from "./public-access.mjs";

const ID = /^[a-f0-9]{32}$/;
const MEDIA = /^\/videos\/([a-f0-9]{32})\/([a-f0-9]{32})\/(?:(?:(360p|480p|720p)\/)?(?:index\.m3u8|segment[0-9]{5}\.ts)|master\.m3u8)$/;
const MAX_BODY = 16 * 1024 * 1024;

export function mediaPath(path) {
  const match = typeof path === "string" && path.match(MEDIA);
  return match ? {id: match[1], version: match[2], representation: match[3] ?? null} : null;
}

export function acceptItem(item) {
  const match = mediaPath(item?.manifest_path);
  const adaptive = item?.stream_type === "adaptive";
  if (!match || match.id !== item.id || !ID.test(item.id) || typeof item.title !== "string" ||
      !["fixed", "adaptive"].includes(item.stream_type) || match.representation ||
      !item.manifest_path.endsWith(adaptive ? "/master.m3u8" : "/index.m3u8") ||
      !Array.isArray(item.qualities) || item.qualities.length < 1 || item.qualities.length > 3) {
    throw new Error("O catálogo retornou uma mídia fora do contrato.");
  }
  const profiles = item.qualities.map(q => q?.profile);
  if (adaptive && (profiles.length < 2 || new Set(profiles).size !== profiles.length ||
      !profiles.every(profile => ["360p", "480p", "720p"].includes(profile)))) {
    throw new Error("Qualidades adaptativas inválidas no catálogo.");
  }
  return item;
}

export function validateTarget(raw, base, asset) {
  const url = new URL(raw);
  const canonical = objectPath(url, base);
  const path = mediaPath(canonical);
  if (url.origin !== new URL(base).origin || raw !== base + canonical || !path ||
      path.id !== asset.id || path.version !== asset.version) {
    throw new Error("Objeto fora da fonte ou da versão autorizada.");
  }
  return url;
}

export async function getCatalog(base, fetchPage = fetch) {
  const items = [];
  const signal = AbortSignal.timeout(18000);
  let after = "";
  let last = "";
  for (let page = 0; page < 50; page++) {
    const url = new URL(base).pathname === "/" ? new URL("/api/v1/catalog", base) : new URL(base + "/api/v1/catalog");
    url.searchParams.set("limit", "20");
    if (after) url.searchParams.set("after", after);
    const response = await fetchPage(url, publicOptions(url, {
      credentials: "omit", redirect: "error", signal: AbortSignal.any([signal, AbortSignal.timeout(6500)]),
    }));
    if (!response.ok) throw new Error("Catálogo indisponível (HTTP " + response.status + ").");
    const data = await response.json();
    if (!Array.isArray(data?.items) || data.items.length > 20) throw new Error("Página inválida do catálogo.");
    for (const item of data.items) {
      acceptItem(item);
      if (item.id <= last) throw new Error("Ordem ou cursor inválido no catálogo.");
      items.push(item);
      last = item.id;
    }
    if (data.next_after === null) return items;
    if (!ID.test(data.next_after) || data.next_after !== last || data.next_after <= after) {
      throw new Error("Cursor inválido no catálogo.");
    }
    after = data.next_after;
  }
  throw new Error("Catálogo acima do limite de 50 páginas.");
}

const resourceTimings = [];
let timingObserver;

function rememberTimings(entries) {
  for (const entry of entries) {
    if (entry.initiatorType === "fetch") {
      resourceTimings.push(entry);
    }
  }

  if (resourceTimings.length > 4096) {
    resourceTimings.splice(0, resourceTimings.length - 4096);
  }
}

if (typeof window !== "undefined") {
  performance.setResourceTimingBufferSize?.(10000);

  try {
    timingObserver = new PerformanceObserver(list => {
      rememberTimings(list.getEntries());
    });

    timingObserver.observe({
      type: "resource",
      buffered: true
    });
  } catch {
    timingObserver = undefined;
  }
}

function delivery(url, start) {
  rememberTimings(timingObserver?.takeRecords() ?? []);

  const entries = [
    ...performance.getEntriesByName(url, "resource"),
    ...resourceTimings.filter(e => e.name === url)
  ];

  const matches = new Map();

  for (const e of entries) {
    if (e.initiatorType !== "fetch") continue;
    if (Math.abs(e.startTime - start) >= 40) continue;

    const key = `${e.startTime}:${e.responseEnd}`;
    matches.set(key, e);
  }

  if (matches.size !== 1) return "unconfirmed";

  const entry = matches.values().next().value;

  if (entry.deliveryType === "cache") {
    return "browser-cache";
  }

  if (entry.transferSize > 0 &&
      entry.encodedBodySize > 0) {
    return "network";
  }

  return "unconfirmed";
}

function stats() {
  return {aborted: false, loaded: 0, retry: 0, total: 0, chunkCount: 0, bwEstimate: 0,
    loading: {start: 0, first: 0, end: 0}, parsing: {start: 0, end: 0},
    buffering: {start: 0, first: 0, end: 0}};
}

const EXPERIMENTAL_ACCEPT = "application/vnd.minicdn.browser-experimental";

export async function browserCachePolicy(source, mode) {
  if (mode === "normal") return "normal";
  if (source.id === "origin") return "origin-no-store";
  const message = "Modo Experimental indisponível nesta fonte. Atualize o Edge ou escolha Normal.";
  try {
    const response = await publicFetch(source.url + "/_diag/browser-cache", {
      mode: "cors", credentials: "omit", redirect: "error", cache: "no-store",
      signal: AbortSignal.timeout(4000),
    });
    if (response.ok && (await response.text()).trim() === "experimental-v1") return "edge-experimental-v1";
  } catch { /* A confirmação é obrigatória antes de iniciar o player. */ }
  throw new Error(message);
}

export function observedLoader(base, asset, record, policy = "normal", pathProfile = null, routeSnapshot = null) {
  const controlledCache = policy === "edge-experimental-v1";
  const accept = pathProfile
    ? `application/vnd.minicdn.${pathProfile}-${controlledCache ? "experimental" : "normal"}`
    : controlledCache ? EXPERIMENTAL_ACCEPT : null;
  return class Loader {
    constructor() {
      this.stats = stats();
      this.context = null;
      this.response = null;
      this.controller = null;
      this.finished = false;
    }

    load(context, config, callbacks) {
      this.context = context;
      this.routeSnapshot = routeSnapshot?.() ?? null;
      this.controller = new AbortController();
      this.stats.loading.start = performance.now();
      const time = this.stats.loading.start;
      const utc = new Date(performance.timeOrigin + time).toISOString();
      const finish = (error) => {
        if (this.finished) return false;
        this.finished = true;
        clearTimeout(this.timer);
        const loading = this.stats.loading;
        loading.end = this.bodyFinished ?? performance.now();
        const url = this.url;
        const status = this.response?.status ?? null;
        const classify = () => url && this.response && !error ? delivery(url.href, this.fetchStarted ?? time) : "unconfirmed";
        const first = this.firstByte ?? null;
        const transfer = first === null ? null : loading.end - first;
        const path = url ? objectPath(url, this.routeSnapshot?.base ?? base) : null;
        const segment = Boolean(path?.endsWith(".ts"));

        const response = this.response;
        const requestId = response?.headers.get("X-Request-ID") ?? null;
        const goodput = segment && this.bodyReads > 1 && transfer >= 2 ? this.stats.loaded * 8000 / transfer : null;
        const emit = transport => {
          const verified = transport === "network";
          record({
            utc, started_ms: time, path, method: "GET", status, bytes: response && !error ? this.stats.loaded : null,
            kind: path?.endsWith(".m3u8") ? "manifest" : segment ? "segment" : "unknown",
            representation: path ? mediaPath(path).representation : null,
            headers_ms: this.headersReceived == null ? null : this.headersReceived - time,
            first_byte_ms: first === null ? null : first - time, total_ms: loading.end - time,
            body_ms: transfer, transport, cache_status_header: response?.headers.get("X-Cache-Status") ?? null,
            cache_status: verified ? response.headers.get("X-Cache-Status") : null,
            request_id: verified ? requestId : null,
            response_request_id: /^[a-f0-9]{32}$/.test(requestId) ? requestId : null,
            failed_request_id: [502, 503, 504].includes(status) && /^[a-f0-9]{32}$/.test(requestId) ? requestId : null,
            edge_id: verified ? response.headers.get("X-Edge-ID") : null,
            throughput_bps: verified ? goodput : null,
            error,
          }, this.routeSnapshot);
        };
        const initial = classify();
        // Resource Timing pode chegar após a resolução do corpo. O HLS segue imediatamente.
        if (initial === "unconfirmed" && response && !error) {
          const retry = remaining => {
            const transport = classify();

            if (transport !== "unconfirmed" || remaining === 0) {
              emit(transport);
            } else {
              setTimeout(() => retry(remaining - 1), 50);
            }
          };

          setTimeout(() => retry(2), 50);
        }
        else emit(initial);
        return true;
      };
      this.finish = finish;
      const timeout = Math.min(config.loadPolicy?.maxLoadTimeMs || 12000, 15000);
      this.timer = setTimeout(() => {
        if (!finish("timeout")) return;
        this.controller.abort();
        callbacks.onTimeout(this.stats, context, this.response);
      }, timeout);
      this.read(context).then(data => {
        if (!finish(null)) return;
        callbacks.onSuccess({url: this.routeSnapshot ? context.url : this.url.href, data, code: this.response.status}, this.stats, context, this.response);
      }, error => {
        const reason = error instanceof TypeError ? "network-or-cors" : error.message;
        if (!finish(reason)) return;
        callbacks.onError({code: this.response?.status ?? 0, text: reason}, context, this.response, this.stats);
      });
    }

    async read(context) {
      const logical = validateTarget(context.url, base, asset);
      const target = this.routeSnapshot?.base ?? base;
      this.url = validateTarget(target + objectPath(logical, base), target, asset);
      if (context.rangeEnd || context.rangeStart || context.headers && Object.keys(context.headers).length) {
        throw new Error("unexpected-request-headers");
      }
      this.fetchStarted = performance.now();
      this.response = await publicFetch(this.url, {mode: "cors", credentials: "omit", redirect: "error",
        ...(policy === "normal" ? {} : {cache: "no-store"}),
        ...(accept ? {headers: {Accept: accept}} : {}),
        signal: this.controller.signal});
      this.headersReceived = performance.now();
      if (!this.response.ok) {
        await this.response.body?.cancel();
        throw new Error("HTTP " + this.response.status);
      }
      if (policy === "edge-experimental-v1" &&
          (this.response.headers.get("X-MiniCDN-Browser-Cache") !== "experimental-v1" ||
           !/(^|,)\s*no-store\s*(,|$)/i.test(this.response.headers.get("Cache-Control") ?? "") ||
           this.response.headers.get("X-Cache-Status") === "BYPASS")) {
        await this.response.body?.cancel();
        throw new Error("experimental-policy-unconfirmed");
      }
      const reader = this.response.body.getReader();
      const chunks = [];
      this.bodyReads = 0;
      try {
        while (true) {
          const {done, value} = await reader.read();
          if (done) break;
          if (this.firstByte == null) {
            this.firstByte = performance.now();
            // O HLS.js usa headers para a estimativa interna. A exportação guarda o corpo separadamente.
            this.stats.loading.first = this.headersReceived;
          }
          this.stats.loaded += value.byteLength;
          if (this.stats.loaded > MAX_BODY) throw new Error("object-too-large");
          chunks.push(value);
          this.bodyReads++;
        }
      } catch (error) {
        this.controller.abort();
        throw error;
      } finally {
        reader.releaseLock();
      }
      this.bodyFinished = performance.now();
      this.stats.total = this.stats.loaded;
      if (!this.stats.loaded) throw new Error("empty-object");
      const bytes = new Uint8Array(this.stats.loaded);
      let offset = 0;
      for (const chunk of chunks) {
        bytes.set(chunk, offset);
        offset += chunk.byteLength;
      }
      return context.responseType === "arraybuffer" ? bytes.buffer : new TextDecoder().decode(bytes);
    }

    getCacheAge() { return null; }
    getResponseHeader(name) { return this.response?.headers.get(name) ?? null; }

    abort() {
      if (!this.controller || this.finished) return;
      this.stats.aborted = true;
      this.finish("cancelled");
      this.controller.abort();
    }

    destroy() { this.abort(); }
  };
}
