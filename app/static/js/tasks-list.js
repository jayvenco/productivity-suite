// Taakgroepen (bij "Groeperen op tag") in-/uitklappen. Zelfde patroon als de
// kanban-swimlanes: puur client-side, status per groepsnaam in localStorage.
document.addEventListener("DOMContentLoaded", () => {
  const STORAGE_KEY = "tasks-collapsed-groups";

  function loadCollapsed() {
    try {
      return new Set(JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]"));
    } catch {
      return new Set();
    }
  }

  function saveCollapsed(set) {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify([...set]));
    } catch {
      /* privénavigatie of volle opslag: dan onthoudt de sessie het gewoon niet */
    }
  }

  const collapsed = loadCollapsed();

  function applyCollapsed(name, isCollapsed) {
    const toggle = document.querySelector(`[data-group-toggle="${CSS.escape(name)}"]`);
    const block = document.querySelector(`[data-group-block="${CSS.escape(name)}"]`);
    if (!toggle || !block) return;
    block.hidden = isCollapsed;
    const arrow = toggle.querySelector(".task-group-toggle-arrow");
    if (arrow) arrow.textContent = isCollapsed ? "▸" : "▾";
  }

  document.querySelectorAll("[data-group-toggle]").forEach((toggle) => {
    applyCollapsed(toggle.dataset.groupToggle, collapsed.has(toggle.dataset.groupToggle));
  });

  document.addEventListener("click", (event) => {
    const toggle = event.target.closest("[data-group-toggle]");
    if (!toggle) return;
    const name = toggle.dataset.groupToggle;
    const isCollapsed = !collapsed.has(name);
    if (isCollapsed) {
      collapsed.add(name);
    } else {
      collapsed.delete(name);
    }
    saveCollapsed(collapsed);
    applyCollapsed(name, isCollapsed);
  });

  // Op brede schermen staat de lijst links en de inhoud van de gekozen taak rechts; daar kiest
  // een klik op de kaart de taak (dubbelklik = bewerken). Op smalle schermen opent een klik
  // zoals voorheen direct de bewerkpagina.
  const split = window.matchMedia("(min-width: 1100px)");
  const SELECTED_KEY = "tasks-selected";

  const pane = document.querySelector(".task-preview");
  const idOf = (card) => card.dataset.href.split("/")[2];
  let wanted = null;

  async function select(card) {
    const id = idOf(card);
    wanted = id;
    document.querySelectorAll(".task-card").forEach((el) => {
      el.classList.toggle("task-card-selected", el === card);
    });
    try { sessionStorage.setItem(SELECTED_KEY, id); } catch { /* niet erg */ }
    let body = '<p class="task-preview-empty">Kon de taak niet laden.</p>';
    try {
      const response = await fetch(`/tasks/${id}/preview`);
      if (response.ok && !response.redirected) body = await response.text();
    } catch { /* melding hierboven */ }
    if (wanted !== id) return; // inmiddels een andere taak gekozen
    pane.innerHTML = body; // servergerenderd en opgeschoond
    pane.scrollTop = 0;
  }

  if (split.matches && pane) {
    let previous = null;
    try { previous = sessionStorage.getItem(SELECTED_KEY); } catch { /* niet erg */ }
    const cards = [...document.querySelectorAll(".task-card")];
    const start = cards.find((card) => idOf(card) === previous) || cards[0];
    if (start) select(start);
  }

  // Hele taakkaart is klikbaar (behalve de checkbox, tags en de knoppen, die hun eigen
  // gedrag hebben) -- zelfde patroon als de notitie-/snippet-kaarten.
  document.addEventListener("click", (event) => {
    const title = event.target.closest(".task-card-title-link");
    if (!title && event.target.closest("input, button, a, form")) return;
    const card = event.target.closest(".task-card");
    if (!card) return;
    if (!split.matches) {
      if (!title) window.location = card.dataset.href;
      return;
    }
    if (event.metaKey || event.ctrlKey || event.shiftKey) return; // bv. openen in nieuw tabblad
    event.preventDefault();
    select(card);
  });

  document.addEventListener("dblclick", (event) => {
    if (event.target.closest("input, button, form")) return;
    const card = event.target.closest(".task-card");
    if (card) window.location = card.dataset.href;
  });
});
