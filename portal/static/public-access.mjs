// Only same-origin HTTPS requests use gateway credentials and the ngrok warning bypass.
export function publicOptions(input, options = {}) {
  if (!globalThis.location || location.protocol !== "https:") return options;
  const url = new URL(input, location.href);
  if (url.origin !== location.origin) return options;
  const headers = new Headers(options.headers);
  headers.set("ngrok-skip-browser-warning", "1");
  return {...options, headers, credentials: "same-origin"};
}
export function publicFetch(input, options = {}) {
  return fetch(input, publicOptions(input, options));
}
export function sourceBase(value, publicAccess = false) {
  const url = new URL(value);
  if (!publicAccess) return url.origin;
  if (!globalThis.location || url.origin !== location.origin || url.protocol !== "https:" ||
      url.username || url.password || url.search || url.hash ||
      !/^\/__public\/(edge1|edge2|origin|catalog|experiment-origin|experiment-catalog)$/.test(url.pathname)) {
    throw new Error("Endereço público fora do contrato.");
  }
  return url.origin + url.pathname;
}
export function objectPath(url, base) {
  const prefix = new URL(base).pathname;
  return prefix === "/" ? url.pathname : url.pathname.slice(prefix.length);
}
