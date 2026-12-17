const desktop = "(min-width: 701px) and (pointer: fine)";
const arrows = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1]};
const clamp = (value, min, max) => Math.max(min, Math.min(value, max));
const px = (element, key, value) => {
  const next = value + "px";
  if (element.style.getPropertyValue(key) !== next) element.style.setProperty(key, next);
};

export function mountFloatingPanels(dock) {
  const layout = matchMedia(desktop);
  const panels = [...dock.querySelectorAll(".float-panel")];
  const fits = [];
  function raise(panel) {
    for (const item of panels) item.toggleAttribute("data-front", item === panel);
  }

  for (const panel of panels) {
    const title = panel.querySelector("h2").textContent.trim();
    const header = panel.querySelector(".float-panel-head");
    const move = panel.querySelector("[data-float-move]");
    const resize = panel.querySelector("[data-float-resize]");
    const fromLeft = panel.dataset.resizeFrom === "left";
    const collapse = panel.querySelector("[data-float-collapse]");
    const body = panel.querySelector(".float-panel-body");
    let position;
    let interaction;

    function fit() {
      if (!layout.matches || panel.hidden || !dock.clientWidth || !dock.clientHeight || !position) return;
      const {offsetWidth:width, offsetHeight:height} = panel;
      px(panel, "--float-x", clamp(position.x, 0, dock.clientWidth - width));
      px(panel, "--float-y", clamp(position.y, 0, dock.clientHeight - height));
    }
    fits.push(fit);

    function change(kind, box, dx, dy) {
      if (kind === "move") {
        position = {x:box.x + dx, y:box.y + dy};
        fit();
        position = {x:panel.offsetLeft, y:panel.offsetTop};
      } else {
        const minWidth = Math.min(260, dock.clientWidth);
        const minHeight = Math.min(150, dock.clientHeight);
        const right = box.x + box.width;
        const available = fromLeft ? right : dock.clientWidth - box.x;
        const width = clamp(box.width + (fromLeft ? -dx : dx), minWidth, available);
        px(panel, "--float-width", width);
        if (fromLeft && position) position = {x:right - width, y:box.y};
        px(panel, "--float-height", clamp(box.height + dy, minHeight, dock.clientHeight - box.y));
        fit();
      }
    }

    function dimensions() {
      return {x:panel.offsetLeft, y:panel.offsetTop, width:panel.offsetWidth, height:panel.offsetHeight};
    }
    function bindGrip(handle, keyTarget, kind) {
      handle.addEventListener("pointerdown", event => {
        if (!layout.matches || event.button !== 0 || interaction) return;
        if (event.target.closest("button") && !keyTarget.contains(event.target)) return;
        interaction = {id:event.pointerId, x:event.clientX, y:event.clientY, box:dimensions()};
        handle.setPointerCapture(event.pointerId);
        panel.dataset.adjusting = kind;
      });
      handle.addEventListener("pointermove", event => {
        if (interaction?.id !== event.pointerId || !handle.hasPointerCapture(event.pointerId)) return;
        change(kind, interaction.box, event.clientX - interaction.x, event.clientY - interaction.y);
      });
      handle.addEventListener("lostpointercapture", event => {
        if (interaction?.id !== event.pointerId) return;
        interaction = null;
        delete panel.dataset.adjusting;
      });
      keyTarget.addEventListener("keydown", event => {
        if (!Object.hasOwn(arrows, event.key)) return;
        event.preventDefault();
        const [x, y] = arrows[event.key];
        const step = event.shiftKey ? 32 : 8;
        change(kind, dimensions(), x * step, y * step);
      });
    }
    bindGrip(header, move, "move");
    bindGrip(resize, resize, "resize");
    panel.addEventListener("pointerdown", () => raise(panel));
    panel.addEventListener("focusin", () => raise(panel));

    collapse.addEventListener("click", () => {
      const minimized = panel.toggleAttribute("data-minimized");
      body.hidden = minimized;
      resize.hidden = minimized;
      collapse.setAttribute("aria-expanded", String(!minimized));
      collapse.title = minimized ? "Expandir" : "Minimizar";
      collapse.setAttribute("aria-label", collapse.title + " " + title);
      collapse.querySelector('[data-icon="minus"]').hidden = minimized;
      collapse.querySelector('[data-icon="plus"]').hidden = !minimized;
      fit();
    });
  }
  function refresh() {
    for (const fit of fits) fit();
  }
  const observer = new ResizeObserver(refresh);
  observer.observe(dock);
  for (const panel of panels) observer.observe(panel);
  layout.addEventListener("change", refresh);
  return refresh;
}
