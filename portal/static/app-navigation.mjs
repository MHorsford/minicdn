export function mountAppNavigation(header) {
  const toggle = header.querySelector("#app-menu-toggle");
  const menu = header.querySelector("#app-menu");
  const narrow = matchMedia("(max-width: 1100px)");

  function setOpen(open, restoreFocus = false) {
    header.toggleAttribute("data-menu-open", open);
    toggle.setAttribute("aria-expanded", String(open));
    if (restoreFocus) toggle.focus();
  }

  toggle.addEventListener("click", () => setOpen(!header.hasAttribute("data-menu-open")));
  header.addEventListener("keydown", event => {
    if (event.key !== "Escape" || !header.hasAttribute("data-menu-open")) return;
    event.preventDefault();
    setOpen(false, true);
  });
  menu.addEventListener("click", event => {
    if (!narrow.matches || !event.target.closest("a, button")) return;
    const restoreFocus = menu.contains(document.activeElement);
    setOpen(false, restoreFocus);
  });
  header.addEventListener("focusout", event => {
    if (event.relatedTarget && !header.contains(event.relatedTarget)) setOpen(false);
  });
  document.addEventListener("pointerdown", event => {
    if (!header.contains(event.target) && header.hasAttribute("data-menu-open")) setOpen(false);
  });
  narrow.addEventListener("change", () => setOpen(false, narrow.matches && menu.contains(document.activeElement)));
}
