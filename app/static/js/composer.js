// Invoerscherm voor notities en taken: bijlage-knop, volledig scherm en Ctrl/Cmd+Enter = opslaan.
document.addEventListener("DOMContentLoaded", () => {
  const form = document.querySelector("form.composer");
  if (!form) return;

  form.addEventListener("click", (event) => {
    const button = event.target.closest("[data-composer]");
    if (!button) return;
    if (button.dataset.composer === "attach") {
      form.querySelector('.rich-toolbar [data-cmd="insertImage"]')?.click();
    } else if (button.dataset.composer === "expand") {
      form.classList.toggle("composer-expanded");
    }
  });

  form.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
      event.preventDefault();
      form.requestSubmit();
    } else if (event.key === "Escape") {
      form.classList.remove("composer-expanded");
    }
  });

  if (!form.querySelector(".composer-title").value) {
    (form.querySelector(".rich-editor") || form.querySelector(".composer-title")).focus();
  }
});
