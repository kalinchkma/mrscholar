/**
 * Scroll an element into view inside its own scroll pane only.
 *
 * `Element.scrollIntoView` also scrolls every ancestor, including ones with
 * `overflow: hidden` (the app shell, body), which drags the sidebar and title
 * bar along with the page. This scrolls just the nearest scrollable ancestor.
 */
export function scrollPaneOf(el: Element): HTMLElement | null {
  for (let p = el.parentElement; p; p = p.parentElement) {
    const oy = getComputedStyle(p).overflowY;
    if (oy === "auto" || oy === "scroll") return p;
  }
  return null;
}

export function scrollIntoPane(el: Element, opts: { offset?: number; smooth?: boolean } = {}): boolean {
  const pane = scrollPaneOf(el);
  if (!pane) return false;
  const top = el.getBoundingClientRect().top - pane.getBoundingClientRect().top + pane.scrollTop - (opts.offset ?? 0);
  pane.scrollTo({ top: Math.max(0, top), behavior: opts.smooth === false ? "auto" : "smooth" });
  return true;
}
