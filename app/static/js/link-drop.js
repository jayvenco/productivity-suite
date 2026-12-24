// Sleep een weblink op de pagina (of het menu-item) Notities/Taken: er wordt
// automatisch een notitie of taak met titel, samenvatting en tag "web" van gemaakt.
(() => {
  const KINDS = { "/notes": "note", "/tasks": "task" };
  let toastTimer;
  let marked = null;

  const toast = (message, keep) => {
    let el = document.getElementById("link-drop-toast");
    if (!el) {
      el = document.createElement("div");
      el.id = "link-drop-toast";
      el.className = "link-drop-toast";
      el.setAttribute("role", "status");
      document.body.appendChild(el);
    }
    el.textContent = message;
    el.hidden = false;
    clearTimeout(toastTimer);
    if (!keep) toastTimer = setTimeout(() => { el.hidden = true; }, 5000);
  };

  const mark = (element) => {
    if (marked === element) return;
    marked?.classList.remove("link-drop-over");
    marked = element;
    marked?.classList.add("link-drop-over");
  };

  // Waar mag er losgelaten worden? Geeft {kind, element} of null.
  const zone = (event) => {
    const types = Array.from(event.dataTransfer?.types || []);
    if (!types.includes("text/uri-list") || types.includes("Files")) return null;
    const nav = event.target.closest?.('a.nav-item[href="/notes"], a.nav-item[href="/tasks"]');
    if (nav) return { kind: KINDS[nav.getAttribute("href")], element: nav };
    const kind = KINDS[location.pathname];
    const main = document.querySelector(".main");
    return kind && main ? { kind, element: main } : null;
  };

  document.addEventListener("dragover", (event) => {
    const target = zone(event);
    mark(target?.element || null);
    if (!target) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "copy";
  });

  document.addEventListener("dragleave", (event) => { if (!event.relatedTarget) mark(null); });
  document.addEventListener("dragend", () => mark(null));

  document.addEventListener("drop", async (event) => {
    const target = zone(event);
    mark(null);
    if (!target) return;
    event.preventDefault();
    const url = event.dataTransfer.getData("text/uri-list")
      .split(/\r?\n/).find((line) => line && !line.startsWith("#"));
    // Eigen links (bv. een kaart die per ongeluk versleept wordt) negeren.
    if (!url || !/^https?:\/\//i.test(url) || new URL(url).origin === location.origin) return;

    toast("Link ophalen en samenvatten…", true);
    try {
      const response = await fetch("/clip", { method: "POST", body: new URLSearchParams({ url, kind: target.kind }) });
      const result = await response.json().catch(() => ({}));
      if (!response.ok || !result.id) throw new Error(result.detail || "Opslaan is niet gelukt.");
      const label = target.kind === "note" ? "Notitie" : "Taak";
      let message = `${label} toegevoegd: ${result.title}`;
      if (!result.fetched) message += " (pagina kon niet opgehaald worden, alleen de link bewaard)";
      if (KINDS[location.pathname] === target.kind) {
        sessionStorage.setItem("link-drop-message", message);
        location.reload();
      } else {
        toast(message);
      }
    } catch (error) {
      toast(error.message);
    }
  });

  document.addEventListener("DOMContentLoaded", () => {
    const message = sessionStorage.getItem("link-drop-message");
    if (!message) return;
    sessionStorage.removeItem("link-drop-message");
    toast(message);
  });
})();
