// Knipperend blokcursor. Browsers met `caret-shape: block` doen dit zelf (zie app.css);
// voor de andere (Safari, Firefox) tekent dit script het blokje over de invoegplek.
(() => {
  if (document.documentElement.dataset.cursor !== "block" || CSS.supports("caret-shape", "block")) return;

  const block = document.createElement("span");
  block.className = "block-cursor";
  block.hidden = true;
  const FIELDS = 'textarea, input[type="text"], input[type="search"], input:not([type])';
  const MIRRORED = ["boxSizing", "width", "paddingTop", "paddingRight", "paddingBottom", "paddingLeft",
    "borderTopWidth", "borderRightWidth", "borderBottomWidth", "borderLeftWidth", "fontFamily", "fontSize",
    "fontWeight", "fontStyle", "letterSpacing", "lineHeight", "textTransform", "textIndent", "tabSize"];

  // Positie van de invoegplek in een tekstveld: nagebouwd met een onzichtbare kopie.
  function fieldCaret(field) {
    if (field.selectionStart !== field.selectionEnd) return null;
    const style = getComputedStyle(field);
    const copy = document.createElement("div");
    MIRRORED.forEach((name) => { copy.style[name] = style[name]; });
    Object.assign(copy.style, { position: "absolute", visibility: "hidden", top: "0", left: "0",
      whiteSpace: field.tagName === "TEXTAREA" ? "pre-wrap" : "pre", overflowWrap: "break-word" });
    copy.textContent = field.value.slice(0, field.selectionStart);
    const marker = document.createElement("span");
    marker.textContent = "\u200b";
    copy.appendChild(marker);
    document.body.appendChild(copy);
    const box = field.getBoundingClientRect();
    const rect = { left: box.left + marker.offsetLeft - field.scrollLeft,
      top: box.top + marker.offsetTop - field.scrollTop, height: marker.offsetHeight };
    copy.remove();
    const inside = rect.left >= box.left && rect.left <= box.right && rect.top >= box.top - 2 && rect.top < box.bottom;
    return inside ? rect : null;
  }

  function editorCaret() {
    const selection = window.getSelection();
    if (!selection.rangeCount || !selection.isCollapsed) return null;
    const range = selection.getRangeAt(0);
    let rect = range.getClientRects()[0];
    if (rect) return rect;
    // Lege regel: een lege selectie heeft geen maat, neem die van het element.
    const node = range.startContainer.nodeType === 3 ? range.startContainer.parentElement : range.startContainer;
    const box = node.getBoundingClientRect();
    const style = getComputedStyle(node);
    return { left: box.left + parseFloat(style.paddingLeft), top: box.top + parseFloat(style.paddingTop),
      height: parseFloat(style.fontSize) * 1.2 };
  }

  function update() {
    const active = document.activeElement;
    let rect = null;
    if (active?.matches(FIELDS)) rect = fieldCaret(active);
    else if (active?.isContentEditable) rect = editorCaret();
    block.hidden = !rect;
    if (!rect) return;
    const size = parseFloat(getComputedStyle(active).fontSize);
    const host = active.closest("dialog") || document.body;
    if (block.parentElement !== host) host.appendChild(block);
    Object.assign(block.style, { left: `${rect.left}px`, top: `${rect.top}px`,
      width: `${Math.round(size * 0.6)}px`, height: `${rect.height || size * 1.2}px` });
    block.style.animation = "none"; // tijdens het typen zichtbaar blijven
    void block.offsetWidth;
    block.style.animation = "";
  }

  let pending = false;
  const schedule = () => {
    if (pending) return;
    pending = true;
    requestAnimationFrame(() => { pending = false; update(); });
  };
  ["selectionchange", "input", "keyup", "click", "focusin", "focusout"].forEach((type) => document.addEventListener(type, schedule));
  document.addEventListener("scroll", schedule, true);
  window.addEventListener("resize", schedule);
  document.documentElement.classList.add("block-cursor-drawn");
})();
