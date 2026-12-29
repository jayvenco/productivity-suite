// Herbruikbare rich-text-editor. Elke <textarea data-rich-editor> wordt automatisch een
// WYSIWYG-editor (contenteditable + werkbalk); de textarea blijft verborgen en bevat de HTML, dus
// formulieren werken ongewijzigd. Gebruikt voor notities, taken, kanban-kaarten en de inbox.
//
// Werkbalk: vet, cursief, onderstrepen, doorhalen, koppen, lijsten, afvinkbare checklist,
// citaat, link, code, afbeelding (knop, plakken of slepen), ongedaan maken, opmaak wissen.
// Oudere inhoud in platte tekst/markdown wordt bij het openen omgezet naar HTML.
// API per editor: textarea.richEditor = { editor, getHTML, setHTML, isEmpty, focus, clear }.
(function () {
  const MAX_IMAGE_WIDTH = 1600;
  const HTML_HINT = /<(p|div|br|ul|ol|li|h[1-6]|blockquote|pre|strong|b|em|i|u|s|a|img|hr|table)\b/i;

  const esc = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

  function inlineMarkdown(s) {
    return esc(s)
      .replace(/`([^`]+)`/g, "<code>$1</code>")
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/(^|[^*])\*([^*\s][^*]*)\*/g, "$1<em>$2</em>");
  }

  // Platte tekst/markdown (van vóór de editor) -> HTML, inclusief "- [ ]"-checklists.
  function legacyToHtml(text) {
    const out = [];
    let open = null;
    const close = () => {
      if (open) out.push(`</${open}>`);
      open = null;
    };
    const start = (tag, cls) => {
      const key = tag + (cls || "");
      if (open === key) return;
      close();
      out.push(cls ? `<${tag} class="${cls}">` : `<${tag}>`);
      open = key;
    };
    for (const line of text.replace(/\r/g, "").split("\n")) {
      let m;
      if ((m = line.match(/^\s*[-*]\s*\[([ xX])\]\s*(.*)$/))) {
        start("ul", "rt-checklist");
        out.push(`<li data-checked="${m[1] === " " ? 0 : 1}">${inlineMarkdown(m[2])}</li>`);
      } else if ((m = line.match(/^\s*[-*]\s+(.*)$/))) {
        start("ul");
        out.push(`<li>${inlineMarkdown(m[1])}</li>`);
      } else if ((m = line.match(/^\s*\d+[.)]\s+(.*)$/))) {
        start("ol");
        out.push(`<li>${inlineMarkdown(m[1])}</li>`);
      } else if ((m = line.match(/^#{1,3}\s+(.*)$/))) {
        close();
        out.push(`<h2>${inlineMarkdown(m[1])}</h2>`);
      } else if (line.trim() === "") {
        close();
      } else {
        close();
        out.push(`<p>${inlineMarkdown(line)}</p>`);
      }
    }
    close();
    return out.join("");
  }

  function fileToDataUrl(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onerror = reject;
      reader.onload = () => {
        const original = reader.result;
        if (file.type === "image/gif" || file.type === "image/svg+xml") return resolve(original);
        const img = new Image();
        img.onerror = () => resolve(original);
        img.onload = () => {
          if (img.width <= MAX_IMAGE_WIDTH) return resolve(original);
          const canvas = document.createElement("canvas");
          canvas.width = MAX_IMAGE_WIDTH;
          canvas.height = Math.round((img.height * MAX_IMAGE_WIDTH) / img.width);
          canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
          const type = file.type === "image/png" || file.type === "image/webp" ? file.type : "image/jpeg";
          resolve(canvas.toDataURL(type, 0.9));
        };
        img.src = original;
      };
      reader.readAsDataURL(file);
    });
  }

  const TOOLBAR = `
    <button type="button" data-cmd="bold" title="Vet (Cmd/Ctrl+B)"><b>B</b></button>
    <button type="button" data-cmd="italic" title="Cursief (Cmd/Ctrl+I)"><i>I</i></button>
    <button type="button" data-cmd="underline" title="Onderstrepen (Cmd/Ctrl+U)"><u>U</u></button>
    <button type="button" data-cmd="strikeThrough" title="Doorhalen"><s>S</s></button>
    <select data-cmd="formatBlock" title="Kop">
      <option value="p">Normale tekst</option>
      <option value="h2">Kop 1</option>
      <option value="h3">Kop 2</option>
    </select>
    <button type="button" data-cmd="insertUnorderedList" title="Opsomming"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01"/></svg></button>
    <button type="button" data-cmd="insertOrderedList" title="Genummerde lijst"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M10 6h10M10 12h10M10 18h10M4 5l1.5-1v5M4 15h2.5L4 19h2.5"/></svg></button>
    <button type="button" data-cmd="checklist" title="Afvinkbare checklist"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6l2 2 3-4M3 17l2 2 3-4M11 7h10M11 18h10"/></svg></button>
    <button type="button" data-cmd="blockquote" title="Citaat">❝</button>
    <button type="button" data-cmd="createLink" title="Link invoegen"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M10 14a4 4 0 006 .5l3-3a4 4 0 00-5.7-5.7l-1.2 1.2M14 10a4 4 0 00-6-.5l-3 3a4 4 0 005.7 5.7l1.2-1.2"/></svg></button>
    <button type="button" data-cmd="code" title="Code">&lt;/&gt;</button>
    <button type="button" data-cmd="table" title="Tabel invoegen"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 10h18M9 4v16M15 4v16"/></svg></button>
    <span class="rt-table-tools" hidden>
      <button type="button" data-cmd="tbl-row-add" title="Rij eronder toevoegen">+ rij</button>
      <button type="button" data-cmd="tbl-col-add" title="Kolom rechts toevoegen">+ kolom</button>
      <button type="button" data-cmd="tbl-row-del" title="Rij verwijderen">− rij</button>
      <button type="button" data-cmd="tbl-col-del" title="Kolom verwijderen">− kolom</button>
      <button type="button" data-cmd="tbl-del" title="Tabel verwijderen">✕ tabel</button>
    </span>
    <button type="button" data-cmd="diagram" title="Diagram (Mermaid)"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="8" y="3" width="8" height="6" rx="1.5"/><rect x="2" y="15" width="8" height="6" rx="1.5"/><rect x="14" y="15" width="8" height="6" rx="1.5"/><path d="M12 9v3M6 15v-3h12v3"/></svg></button>
    <button type="button" data-cmd="insertImage" title="Afbeelding invoegen (of plak/sleep er een)"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="10" r="1.5"/><path d="M21 16l-5-5-9 9"/></svg></button>
    <button type="button" data-cmd="undo" title="Ongedaan maken">↶</button>
    <button type="button" data-cmd="redo" title="Opnieuw">↷</button>
    <button type="button" data-cmd="removeFormat" title="Opmaak wissen"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M7 20h10M5 15l9-10 6 5-8 9H9z"/></svg></button>
    <button type="button" data-cmd="ai" title="AI: grammatica, herschrijven, samenvatten">✨ AI</button>`;

  function create(textarea) {
    if (textarea.richEditor) return textarea.richEditor;

    const wrap = document.createElement("div");
    wrap.className = "rich-wrap";
    const toolbar = document.createElement("div");
    toolbar.className = "rich-toolbar";
    toolbar.innerHTML = TOOLBAR;
    const editor = document.createElement("div");
    editor.className = "rich-editor";
    editor.contentEditable = "true";
    editor.setAttribute("role", "textbox");
    editor.setAttribute("aria-multiline", "true");
    if (textarea.placeholder) editor.dataset.placeholder = textarea.placeholder;
    const fileInput = document.createElement("input");
    fileInput.type = "file";
    fileInput.accept = "image/*";
    fileInput.hidden = true;

    const diagrams = document.createElement("div");
    diagrams.className = "mermaid-preview";
    wrap.append(toolbar, editor, diagrams, fileInput);
    textarea.parentNode.insertBefore(wrap, textarea);
    textarea.hidden = true;
    textarea.removeAttribute("required"); // een verborgen verplicht veld blokkeert het versturen

    const initial = textarea.value || "";
    editor.innerHTML = (HTML_HINT.test(initial) ? initial : legacyToHtml(initial)) || "<p><br></p>";
    // Elke regel een <p> (anders maakt Chrome kale tekst + <div>'s, wat "eerste regel = titel" breekt).
    try {
      document.execCommand("defaultParagraphSeparator", false, "p");
    } catch (err) {
      /* niet ondersteund: dan blijft het browsergedrag */
    }
    let savedRange = null;

    const isEmpty = () => !editor.querySelector("img, pre.mermaid") && editor.textContent.trim() === "" && !editor.querySelector("li[data-checked]");

    function refresh() {
      editor.classList.toggle("is-empty", isEmpty());
    }

    function normalizeChecklists() {
      editor.querySelectorAll("ul.rt-checklist > li").forEach((li) => {
        if (!li.hasAttribute("data-checked")) li.setAttribute("data-checked", "0");
      });
    }

    function getHTML() {
      normalizeChecklists();
      return isEmpty() ? "" : editor.innerHTML;
    }

    function sync() {
      textarea.value = getHTML();
      refresh();
      showDiagrams();
    }

    // Voorbeeld van de diagrammen onder de editor; de bron zelf staat als blok in de tekst.
    let shownDiagrams = "";
    function showDiagrams() {
      const blocks = Array.from(editor.querySelectorAll("pre.mermaid"));
      blocks.forEach((pre) => { pre.contentEditable = "false"; pre.title = "Klik om het diagram te bewerken"; });
      const key = JSON.stringify(blocks.map((pre) => pre.textContent));
      if (key === shownDiagrams || !window.Diagrams) return;
      shownDiagrams = key;
      diagrams.replaceChildren(...blocks.map((pre) => {
        const box = document.createElement("div");
        box.addEventListener("click", () => editDiagram(pre));
        window.Diagrams.draw(pre.textContent, box);
        return box;
      }));
    }

    function editDiagram(pre) {
      const range = pre ? null : currentRange();
      window.Diagrams?.edit(pre ? pre.textContent : "", (source) => {
        if (pre) {
          if (source === null) pre.remove();
          else pre.textContent = source;
        } else if (source) {
          const block = document.createElement("pre");
          block.className = "mermaid";
          block.textContent = source;
          let anchor = range?.startContainer;
          while (anchor && anchor.parentNode !== editor) anchor = anchor.parentNode;
          if (anchor) anchor.after(block); else editor.appendChild(block);
        }
        if (!editor.lastElementChild || editor.lastElementChild.tagName === "PRE") editor.insertAdjacentHTML("beforeend", "<p><br></p>");
        sync();
      });
    }

    editor.addEventListener("click", (event) => {
      const pre = event.target.closest?.("pre.mermaid");
      if (pre) editDiagram(pre);
    });

    function currentRange() {
      const sel = window.getSelection();
      return sel.rangeCount && editor.contains(sel.anchorNode) ? sel.getRangeAt(0).cloneRange() : null;
    }

    function closestFromSelection(selector) {
      const sel = window.getSelection();
      let node = sel.anchorNode;
      if (!node || !editor.contains(node)) return null;
      if (node.nodeType === 3) node = node.parentNode;
      return node.closest(selector);
    }

    function toggleChecklist() {
      editor.focus();
      if (closestFromSelection("ul.rt-checklist")) {
        document.execCommand("insertUnorderedList"); // lijst helemaal uitzetten
        return;
      }
      if (!closestFromSelection("ul")) document.execCommand("insertUnorderedList");
      const ul = closestFromSelection("ul");
      if (ul) {
        ul.classList.add("rt-checklist");
        ul.querySelectorAll(":scope > li").forEach((li) => li.setAttribute("data-checked", li.getAttribute("data-checked") || "0"));
      }
    }

    function wrapSelectionInCode() {
      const sel = window.getSelection();
      if (!sel.rangeCount) return;
      const range = sel.getRangeAt(0);
      if (range.collapsed) return;
      const code = document.createElement("code");
      code.textContent = range.toString();
      range.deleteContents();
      range.insertNode(code);
      sel.removeAllRanges();
    }

    async function insertImageFiles(files, range) {
      editor.focus();
      if (range) {
        const sel = window.getSelection();
        sel.removeAllRanges();
        sel.addRange(range);
      }
      for (const file of files) {
        document.execCommand("insertImage", false, await fileToDataUrl(file));
      }
      sync();
    }

    const imageFiles = (list) => Array.from(list || []).filter((f) => f.type.startsWith("image/"));

    // ---- Tabellen ----
    const tableTools = toolbar.querySelector(".rt-table-tools");
    const cellFromSelection = () => closestFromSelection("td, th");

    function insertTable() {
      const answer = window.prompt("Tabel: kolommen x rijen (bv. 3x4)", "3x3");
      const m = answer && answer.toLowerCase().match(/^\s*(\d{1,2})\s*[x×*,]\s*(\d{1,3})\s*$/);
      if (!m) return;
      const cols = Math.min(+m[1], 20), rows = Math.min(+m[2], 100);
      let html = "<table><tbody>";
      for (let r = 0; r < rows; r++) {
        html += "<tr>" + (r === 0 ? "<th><br></th>" : "<td><br></td>").repeat(cols) + "</tr>";
      }
      html += "</tbody></table><p><br></p>";
      document.execCommand("insertHTML", false, html);
      updateTableTools();
    }

    function tableAction(cmd) {
      const cell = cellFromSelection();
      if (!cell) return;
      const row = cell.parentElement, table = cell.closest("table");
      const index = Array.from(row.children).indexOf(cell);
      const blank = (tag) => { const c = document.createElement(tag); c.innerHTML = "<br>"; return c; };
      if (cmd === "tbl-row-add") {
        const r = document.createElement("tr");
        Array.from(row.children).forEach(() => r.appendChild(blank("td")));
        row.after(r);
      } else if (cmd === "tbl-col-add") {
        table.querySelectorAll("tr").forEach((tr) => {
          const ref = tr.children[index];
          const c = blank(ref && ref.tagName === "TH" ? "th" : "td");
          if (ref) ref.after(c); else tr.appendChild(c);
        });
      } else if (cmd === "tbl-row-del") {
        if (table.querySelectorAll("tr").length <= 1) table.remove(); else row.remove();
      } else if (cmd === "tbl-col-del") {
        if (row.children.length <= 1) table.remove();
        else table.querySelectorAll("tr").forEach((tr) => tr.children[index] && tr.children[index].remove());
      } else if (cmd === "tbl-del") {
        table.remove();
      }
      if (!editor.querySelector("p, h2, h3, ul, ol, blockquote, pre")) editor.insertAdjacentHTML("beforeend", "<p><br></p>");
      updateTableTools();
    }

    function updateTableTools() {
      tableTools.hidden = !cellFromSelection();
    }
    document.addEventListener("selectionchange", () => {
      if (document.activeElement === editor) updateTableTools();
    });

    // Tab / Shift+Tab springt naar de volgende/vorige cel; Tab in de laatste cel voegt een rij toe.
    editor.addEventListener("keydown", (event) => {
      if (event.key !== "Tab") return;
      const cell = cellFromSelection();
      if (!cell) return;
      event.preventDefault();
      const cells = Array.from(cell.closest("table").querySelectorAll("th, td"));
      let i = cells.indexOf(cell) + (event.shiftKey ? -1 : 1);
      if (i >= cells.length) { tableAction("tbl-row-add"); i = cells.indexOf(cell) + 1; return focusCell(cell.closest("table"), i); }
      if (i >= 0) focusCell(cell.closest("table"), i);
    });
    function focusCell(table, i) {
      const c = table.querySelectorAll("th, td")[i];
      if (!c) return;
      const range = document.createRange();
      range.selectNodeContents(c);
      range.collapse(true);
      const sel = window.getSelection();
      sel.removeAllRanges();
      sel.addRange(range);
      sync();
    }

    // Werkbalk: mousedown niet laten stelen van de selectie in de editor.
    toolbar.addEventListener("mousedown", (event) => {
      if (event.target.closest("button")) event.preventDefault();
    });

    toolbar.addEventListener("click", (event) => {
      const button = event.target.closest("button[data-cmd]");
      if (!button) return;
      event.preventDefault();
      const cmd = button.dataset.cmd;
      if (cmd === "ai") {
        window.RichAI?.open(editor, button, sync); // vóór focus(): de selectie blijft zoals ze was
        return;
      }
      if (cmd === "diagram") {
        editDiagram(null);
        return;
      }
      editor.focus();
      if (cmd === "createLink") {
        const url = window.prompt("Link-URL:", "https://");
        if (url) document.execCommand("createLink", false, url);
      } else if (cmd === "code") {
        wrapSelectionInCode();
      } else if (cmd === "checklist") {
        toggleChecklist();
      } else if (cmd === "table") {
        insertTable();
      } else if (cmd.startsWith("tbl-")) {
        tableAction(cmd);
      } else if (cmd === "blockquote") {
        document.execCommand("formatBlock", false, closestFromSelection("blockquote") ? "p" : "blockquote");
      } else if (cmd === "insertImage") {
        savedRange = currentRange();
        fileInput.click();
      } else {
        document.execCommand(cmd, false, null);
      }
      sync();
    });

    toolbar.querySelector("select[data-cmd='formatBlock']").addEventListener("change", (event) => {
      editor.focus();
      document.execCommand("formatBlock", false, event.target.value);
      sync();
    });

    fileInput.addEventListener("change", () => {
      const files = imageFiles(fileInput.files);
      fileInput.value = "";
      if (files.length) insertImageFiles(files, savedRange);
    });

    editor.addEventListener("paste", (event) => {
      const files = imageFiles(event.clipboardData && event.clipboardData.files);
      if (!files.length) return; // gewone tekst-paste: standaardgedrag
      event.preventDefault();
      insertImageFiles(files, null);
    });

    editor.addEventListener("dragover", (event) => {
      if (event.dataTransfer && [...event.dataTransfer.types].includes("Files")) event.preventDefault();
    });

    editor.addEventListener("drop", (event) => {
      const files = imageFiles(event.dataTransfer && event.dataTransfer.files);
      if (!files.length) return;
      event.preventDefault();
      insertImageFiles(files, null);
    });

    // Klikken op het vakje van een checklist-item vinkt het af (de ::before-ruimte links).
    editor.addEventListener("click", (event) => {
      const li = event.target.closest && event.target.closest("ul.rt-checklist > li");
      if (!li || !editor.contains(li)) return;
      if (event.clientX - li.getBoundingClientRect().left <= 26) {
        li.setAttribute("data-checked", li.getAttribute("data-checked") === "1" ? "0" : "1");
        sync();
      }
    });

    // Een nieuw item na Enter in een afgevinkt item begint niet afgevinkt.
    editor.addEventListener("keyup", (event) => {
      if (event.key !== "Enter") return;
      const li = closestFromSelection("ul.rt-checklist > li");
      if (li && li.textContent.trim() === "") li.setAttribute("data-checked", "0");
    });

    editor.addEventListener("input", sync);
    editor.addEventListener("blur", sync);
    if (textarea.form) textarea.form.addEventListener("submit", sync);
    sync();

    const api = {
      editor,
      getHTML,
      isEmpty,
      focus: () => editor.focus(),
      setHTML(html) {
        editor.innerHTML = (HTML_HINT.test(html || "") ? html : legacyToHtml(html || "")) || "<p><br></p>";
        sync();
      },
      clear() {
        editor.innerHTML = "<p><br></p>";
        sync();
      },
    };
    textarea.richEditor = api;
    return api;
  }

  window.RichEditor = { create, legacyToHtml };

  document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll("textarea[data-rich-editor]").forEach(create);
  });
})();
