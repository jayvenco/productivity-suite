// Popup voor herinneringen die afgegaan zijn (werkt zolang de app open staat).
(() => {
  const announced = new Set();

  const post = (path, data) => fetch(path, { method: "POST", body: new URLSearchParams(data || {}) });

  const button = (label, secondary, onClick) => {
    const el = document.createElement("button");
    el.type = "button";
    el.className = secondary ? "btn btn-secondary" : "btn";
    el.textContent = label;
    el.addEventListener("click", onClick);
    return el;
  };

  const render = (items) => {
    let box = document.getElementById("reminder-popups");
    if (!box) {
      box = document.createElement("div");
      box.id = "reminder-popups";
      box.className = "reminder-popups";
      document.body.appendChild(box);
    }
    box.replaceChildren(...items.map((item) => {
      const card = document.createElement("div");
      card.className = "reminder-popup";
      card.setAttribute("role", "alertdialog");
      for (const [cls, text] of [["when", `⏰ ${item.when}`], ["title", item.title], ["message", item.message]]) {
        if (!text) continue;
        const line = document.createElement("div");
        line.className = `reminder-popup-${cls}`;
        line.textContent = text;
        card.appendChild(line);
      }
      const actions = document.createElement("div");
      actions.className = "reminder-popup-actions";
      const act = (path, data) => async () => { await post(path, data); card.remove(); };
      actions.append(
        button("Gezien", false, act(`/reminders/${item.id}/dismiss`)),
        button("Over 10 min", true, act(`/reminders/${item.id}/snooze`, { minutes: 10 })),
        button("Over 1 uur", true, act(`/reminders/${item.id}/snooze`, { minutes: 60 })),
      );
      card.appendChild(actions);
      return card;
    }));
  };

  const check = async () => {
    try {
      const response = await fetch("/reminders/due");
      if (!response.ok || response.redirected) return;
      const items = await response.json();
      render(items);
      // Systeemmelding: alleen beschikbaar via https of localhost, en na toestemming.
      if (window.Notification && Notification.permission === "granted") {
        for (const item of items) {
          const key = `${item.id} ${item.when}`;
          if (!announced.has(key)) new Notification(item.title, { body: item.when, tag: key });
          announced.add(key);
        }
      }
    } catch (error) {
      // Even geen verbinding: volgende ronde opnieuw.
    }
  };

  document.addEventListener("DOMContentLoaded", () => {
    check();
    setInterval(check, 30000);
    document.querySelector(".reminder-form")?.addEventListener("submit", () => {
      if (window.Notification && Notification.permission === "default") Notification.requestPermission();
    });
  });
})();
