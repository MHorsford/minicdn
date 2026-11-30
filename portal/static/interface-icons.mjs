// Caminhos dos ícones do protótipo fornecido para a 05.4.
const paths = {
  play: "M8 5v14l12-7z",
  network: "M9 3h6v5H9z M3 16h6v5H3z M15 16h6v5h-6z M12 8v4 M6 16v-4h12v4",
  chart: "M3 3v18h18 M7 15l4-5 4 3 5-7",
  settings: "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z M12 2v3 M12 19v3 M2 12h3 M19 12h3 M5 5l2 2 M17 17l2 2 M19 5l-2 2 M7 17l-2 2",
  package: "M3 7l9-4 9 4v11l-9 4-9-4z M3 7l9 4 9-4 M12 11v11 M7 5l10 5",
  x: "M6 6l12 12 M18 6 6 18",
  reset: "M3 12a9 9 0 1 1 3 7 M3 5v7h7",
  video: "M3 5h13v14H3z M16 10l5-3v10l-5-3",
  gauge: "M4 18a9 9 0 1 1 16 0 M12 14l4-5 M4 18h16",
  timer: "M12 6a8 8 0 1 0 0 16 8 8 0 0 0 0-16z M9 2h6 M12 10v4l3 2",
  activity: "M2 12h5l3-8 4 16 3-8h5",
  loss: "M2 8a16 16 0 0 1 20 0 M5 12a11 11 0 0 1 14 0 M9 16a5 5 0 0 1 6 0 M3 3l18 18",
  users: "M9 3a4 4 0 1 0 0 8 4 4 0 0 0 0-8 M2 21v-3a7 7 0 0 1 14 0v3 M17 4a4 4 0 0 1 0 7 M22 21v-3a6 6 0 0 0-4-6",
  database: "M3 6c0-4 18-4 18 0v12c0 4-18 4-18 0z M3 6c0 4 18 4 18 0 M3 12c0 4 18 4 18 0",
  shield: "M12 2l9 4v6c0 5-5 9-9 10-4-1-9-5-9-10V6z M8 12l3 3 5-6",
};

export function paintIcons(root) {
  const ns = "http://www.w3.org/2000/svg";
  for (const slot of root.querySelectorAll("[data-icon]")) {
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("class", "ico");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    const path = document.createElementNS(ns, "path");
    path.setAttribute("d", paths[slot.dataset.icon]);
    svg.append(path);
    slot.replaceChildren(svg);
  }
}
