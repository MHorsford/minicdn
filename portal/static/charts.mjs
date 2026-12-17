const NS = "http://www.w3.org/2000/svg";

const interventions = {
  network_applied:"Rede aplicada", network_restored:"Rede restaurada",
  client_enter:"Entrada de virtual", client_leave:"Saída de virtual",
  route_assigned:"Rota atribuída", route_reassigned:"Rota reatribuída",
};

export function interventionLabel(row) {
  const label = interventions[row.type ?? row.action];
  if (!label) return null;
  if (row.type === "network_applied" && row.profile) {
    const {link, direction, delay_ms, jitter_ms, loss_pct, rate_mbps} = row.profile;
    return [label, link, direction, delay_ms+" ms de atraso", jitter_ms+" ms de jitter",
      loss_pct+"% de perda", rate_mbps == null ? "banda livre" : rate_mbps+" Mb/s"].join(" · ");
  }
  return [label, row.client_id, row.edge_id ?? row.profile?.link, row.policy].filter(Boolean).join(" · ");
}

export function interventionMarkers(rows, offsetSeconds) {
  return rows.flatMap(row => {
    const label = interventionLabel(row);
    const seconds = offsetSeconds(row);
    return label && Number.isFinite(seconds) ? [[seconds, label]] : [];
  });
}

export function lineChart(title, points, unit, xUnit = "s", {markers = [], domain} = {}) {
  const figure = document.createElement("figure");
  const caption = document.createElement("figcaption");
  caption.textContent = title + " (" + unit + ")";
  figure.append(caption);
  const samples = points.filter(([x, y]) => Number.isFinite(x) && Number.isFinite(y));
  if (!samples.length) {
    const empty = document.createElement("p");
    empty.textContent = "Amostras indisponíveis.";
    figure.append(empty);
    return figure;
  }
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", "0 0 240 90");
  svg.setAttribute("role", "img");
  const times = samples.map(([x]) => x);
  const [minX, maxX] = domain ?? [Math.min(...times), Math.max(...times)];
  const maxY = Math.max(...samples.map(point => point[1]));
  const scaleY = Math.max(.001, maxY);
  svg.setAttribute("aria-label", title + " de " + minX.toFixed(1) + " a " + maxX.toFixed(1) + " " + xUnit);
  const grid = document.createElementNS(NS, "path");
  grid.setAttribute("class", "chart-guide");
  grid.setAttribute("d", "M8 10H232 M8 45H232 M8 80H232");
  const line = document.createElementNS(NS, "path");
  line.setAttribute("class", "chart-line");
  const span = Math.max(.001, maxX-minX);
  let connected = false;
  const path = [];
  for (const [x, y] of points) {
    if (!Number.isFinite(x) || !Number.isFinite(y)) {
      connected = false;
      continue;
    }
    const px = 8+224*(x-minX)/span;
    const py = 80-70*y/scaleY;
    path.push((connected ? "L" : "M") + px + " " + py);
    if (!connected) path.push("l.01 0");
    connected = true;
  }
  line.setAttribute("d", path.join(" "));
  svg.append(grid);
  for (const [seconds, label] of markers) {
    if (seconds < minX || seconds > maxX) continue;
    const mark = document.createElementNS(NS, "line");
    const x = 8+224*(seconds-minX)/span;
    mark.setAttribute("class", "chart-marker");
    mark.setAttribute("x1", x);
    mark.setAttribute("x2", x);
    mark.setAttribute("y1", 8);
    mark.setAttribute("y2", 80);
    const tip = document.createElementNS(NS, "title");
    tip.textContent = seconds.toFixed(2) + " " + xUnit + " · " + label;
    mark.append(tip);
    svg.append(mark);
  }
  svg.append(line);
  const axes = document.createElement("p");
  axes.textContent = minX.toFixed(1) + "–" + maxX.toFixed(1) + " " + xUnit +
    " · máximo " + maxY.toLocaleString("pt-BR", {maximumFractionDigits: 2}) + " " + unit;
  figure.append(svg, axes);
  return figure;
}
