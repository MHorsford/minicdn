const NS = "http://www.w3.org/2000/svg";

export function lineChart(title, points, unit, xUnit = "s") {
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
  const minX = samples[0][0], maxX = samples.at(-1)[0];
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
  svg.append(grid, line);
  const axes = document.createElement("p");
  axes.textContent = minX.toFixed(1) + "–" + maxX.toFixed(1) + " " + xUnit +
    " · máximo " + maxY.toLocaleString("pt-BR", {maximumFractionDigits: 2}) + " " + unit;
  figure.append(svg, axes);
  return figure;
}
