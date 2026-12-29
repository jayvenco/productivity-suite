// Mermaid-diagrammen: in de inhoud staat <pre class="mermaid">bron</pre>. Op leesplekken wordt
// die vervangen door de tekening; in de editor blijft de bron staan met een voorbeeld eronder.
(() => {
  const LIBRARY = "https://cdn.jsdelivr.net/npm/mermaid@11.4.1/dist/mermaid.min.js";
  const VIEWS = ".note-card-preview pre.mermaid, .rich-html pre.mermaid, .note-content pre.mermaid";
  const EXAMPLES = {
    Stroomschema: "flowchart TD\n  A[Start] --> B{Klaar?}\n  B -- ja --> C[Einde]\n  B -- nee --> A",
    Volgorde: "sequenceDiagram\n  Jij->>App: Opslaan\n  App-->>Jij: Bevestiging",
    Planning: "gantt\n  dateFormat YYYY-MM-DD\n  section Project\n  Ontwerp :a1, 2027-01-04, 5d\n  Bouwen :after a1, 10d",
    Mindmap: "mindmap\n  root((Idee))\n    Eerste tak\n    Tweede tak",
  };

  let loading;
  let counter = 0;
  const load = () => {
    loading ||= new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = LIBRARY;
      script.onload = () => {
        const [r, g, b] = (getComputedStyle(document.body).backgroundColor.match(/\d+/g) || [0, 0, 0]).map(Number);
        const dark = r * 0.299 + g * 0.587 + b * 0.114 < 128;
        window.mermaid.initialize({ startOnLoad: false, securityLevel: "strict", theme: dark ? "dark" : "default" });
        resolve(window.mermaid);
      };
      script.onerror = () => { loading = null; script.remove(); reject(new Error("Mermaid kon niet geladen worden.")); };
      document.head.appendChild(script);
    });
    return loading;
  };

  // Tekent `source` in `target`; een fout in de bron komt als tekst in beeld.
  async function draw(source, target) {
    const id = `mermaid-${++counter}`;
    try {
      const mermaid = await load();
      const { svg } = await mermaid.render(id, source);
      target.innerHTML = svg;
      target.classList.remove("mermaid-error");
    } catch (error) {
      document.getElementById(`d${id}`)?.remove();
      target.textContent = `Diagram niet te tekenen: ${String(error.message || error).split("\n")[0]}`;
      target.classList.add("mermaid-error");
    }
  }

  function renderViews() {
    document.querySelectorAll(VIEWS).forEach((pre) => {
      if (pre.closest(".rich-editor")) return;
      const box = document.createElement("div");
      box.className = "mermaid-diagram";
      const source = pre.textContent;
      pre.replaceWith(box);
      draw(source, box);
    });
  }

  // Venster om een diagram te maken of aan te passen. done(null) = verwijderen.
  function edit(source, done) {
    const dialog = document.createElement("dialog");
    dialog.className = "mermaid-dialog";
    dialog.innerHTML = `
      <div class="mermaid-dialog-bar"><strong>Diagram (Mermaid)</strong><span class="mermaid-examples">Voorbeeld:</span></div>
      <textarea rows="9" spellcheck="false" aria-label="Mermaid-bron"></textarea>
      <div class="mermaid-dialog-preview"></div>
      <div class="mermaid-dialog-bar">
        <button type="button" class="btn" data-action="save">Opslaan</button>
        <button type="button" class="btn btn-secondary" data-action="cancel">Annuleren</button>
        <button type="button" class="btn btn-danger" data-action="delete">Verwijderen</button>
      </div>`;
    const input = dialog.querySelector("textarea");
    const preview = dialog.querySelector(".mermaid-dialog-preview");
    let timer;
    const update = () => {
      clearTimeout(timer);
      timer = setTimeout(() => draw(input.value, preview), 400);
    };
    for (const [label, code] of Object.entries(EXAMPLES)) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "btn btn-secondary btn-sm";
      button.textContent = label;
      button.addEventListener("click", () => { input.value = code; update(); });
      dialog.querySelector(".mermaid-examples").appendChild(button);
    }
    input.value = source || EXAMPLES.Stroomschema;
    dialog.querySelector('[data-action="delete"]').hidden = !source;
    input.addEventListener("input", update);
    dialog.addEventListener("click", (event) => {
      const action = event.target.closest("[data-action]")?.dataset.action;
      if (!action) return;
      if (action === "save" && input.value.trim()) done(input.value.trim());
      if (action === "delete") done(null);
      dialog.close();
    });
    dialog.addEventListener("close", () => dialog.remove());
    document.body.appendChild(dialog);
    dialog.showModal();
    update();
  }

  window.Diagrams = { draw, edit };

  document.addEventListener("DOMContentLoaded", () => {
    renderViews();
    new MutationObserver(renderViews).observe(document.body, { childList: true, subtree: true });
  });
})();
