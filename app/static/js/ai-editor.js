// ✨ AI-knop in de rich-text-editor: grammatica, herschrijven, samenvatten, vertalen. Er gaat
// alleen tekst naar OpenAI nadat je een actie kiest; het resultaat zie je eerst als voorbeeld.
window.RichAI = (() => {
  const ACTIONS = [
    ["grammar", "Spelling & grammatica"],
    ["rewrite", "Herschrijven"],
    ["shorter", "Korter maken"],
    ["summarize", "Samenvatten"],
    ["formal", "Zakelijker"],
    ["english", "Vertaal naar Engels"],
    ["dutch", "Vertaal naar Nederlands"],
    ["custom", "Eigen opdracht…"],
  ];
  let panel = null;

  function close() {
    if (panel) panel.remove();
    panel = null;
  }

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text;
    return node;
  }

  function button(label, onClick, primary) {
    const node = element("button", primary ? "btn" : "btn btn-secondary", label);
    node.type = "button";
    node.addEventListener("click", onClick);
    return node;
  }

  // Selectie binnen de editor (of niets = de hele tekst).
  function selectionIn(editor) {
    const sel = window.getSelection();
    if (!sel.rangeCount || sel.isCollapsed) return null;
    const range = sel.getRangeAt(0);
    return editor.contains(range.commonAncestorContainer) ? range.cloneRange() : null;
  }

  // Afbeeldingen blijven lokaal: vervangen door een markering en daarna teruggezet.
  function prepare(editor, range) {
    const box = element("div");
    if (range) box.appendChild(range.cloneContents());
    else box.innerHTML = editor.innerHTML;
    const images = [];
    box.querySelectorAll("img").forEach((img) => {
      images.push(img.cloneNode());
      img.replaceWith(`[[AFBEELDING-${images.length}]]`);
    });
    // Diagrammen gaan ook niet naar de AI: zelfde behandeling als afbeeldingen.
    box.querySelectorAll("pre.mermaid").forEach((pre) => {
      images.push(pre.cloneNode(true));
      pre.replaceWith(`[[AFBEELDING-${images.length}]]`);
    });
    return { html: box.innerHTML, empty: !box.textContent.trim(), images };
  }

  function restore(html, images) {
    const box = element("div");
    let out = html;
    const missing = [];
    images.forEach((img, i) => {
      const mark = `[[AFBEELDING-${i + 1}]]`;
      if (out.includes(mark)) out = out.replace(mark, () => img.outerHTML);
      else missing.push(img.outerHTML);
    });
    box.innerHTML = out + missing.map((m) => `<p>${m}</p>`).join("");
    return box.innerHTML;
  }

  function apply(editor, range, html, mode, sync) {
    const before = editor.innerHTML;
    const box = element("div");
    box.innerHTML = html;
    if (mode === "below") {
      editor.insertAdjacentHTML("beforeend", html);
    } else if (range) {
      // Eén alinea terug voor een stukje tekst: zonder <p> eromheen invoegen.
      const single = box.children.length === 1 && box.firstElementChild.tagName === "P";
      const source = single ? box.firstElementChild : box;
      const fragment = document.createDocumentFragment();
      while (source.firstChild) fragment.appendChild(source.firstChild);
      range.deleteContents();
      range.insertNode(fragment);
    } else {
      editor.innerHTML = html;
    }
    sync();
    return () => {
      editor.innerHTML = before;
      sync();
    };
  }

  function open(editor, anchor, sync) {
    close();
    const range = selectionIn(editor);
    panel = element("div", "ai-panel");
    panel.setAttribute("role", "dialog");
    panel.setAttribute("aria-label", "AI-tekstbewerking");
    const head = element("div", "ai-panel-head");
    head.append(element("strong", "", range ? "✨ AI: geselecteerde tekst" : "✨ AI: hele tekst"), button("×", close));
    const body = element("div", "ai-panel-body");
    const menu = element("div", "ai-panel-actions");
    ACTIONS.forEach(([id, label]) => menu.appendChild(button(label, () => run(id, label))));
    body.append(menu, element("p", "ai-panel-hint", "Na je keuze gaat deze tekst met jouw OpenAI-sleutel naar OpenAI."));
    panel.append(head, body);
    document.body.appendChild(panel);

    async function run(action, label) {
      let instruction = "";
      if (action === "custom") {
        instruction = window.prompt("Wat moet de AI met de tekst doen?") || "";
        if (!instruction.trim()) return;
      }
      const input = prepare(editor, range);
      body.replaceChildren(element("p", "ai-panel-hint", "Bezig…"));
      if (input.empty) {
        body.replaceChildren(element("p", "error", "Er is nog geen tekst om te bewerken."));
        return;
      }
      const current = panel;
      let data;
      try {
        const response = await fetch("/ai/text", {
          method: "POST",
          body: new URLSearchParams({ action, instruction, text: input.html }),
        });
        data = await response.json();
        if (!response.ok) throw new Error(data.detail || "AI-verzoek mislukt.");
      } catch (err) {
        if (current === panel) body.replaceChildren(element("p", "error", err.message || "AI-verzoek mislukt."));
        return;
      }
      if (current !== panel) return; // intussen gesloten

      const result = restore(data.html, input.images);
      const preview = element("div", "ai-panel-preview rich-html");
      preview.innerHTML = result; // door de server opgeschoond
      const done = (mode) => {
        const undo = apply(editor, range, result, mode, sync);
        body.replaceChildren(element("p", "ai-panel-hint", "Aangepast. Vergeet niet op te slaan."));
        const row = element("div", "ai-panel-actions");
        row.append(button("Ongedaan maken", () => { undo(); close(); }), button("Sluiten", close, true));
        body.appendChild(row);
      };
      const row = element("div", "ai-panel-actions");
      const summary = action === "summarize";
      row.append(
        button("Vervangen", () => done("replace"), !summary),
        button("Eronder invoegen", () => done("below"), summary),
        button("Annuleren", close),
      );
      body.replaceChildren(element("p", "ai-panel-hint", label), preview, row);
    }
  }

  return { open, close };
})();
