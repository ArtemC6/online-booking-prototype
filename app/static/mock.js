"use strict";

const root = document.getElementById("app");
const opened = new Set();

async function refresh() {
  const [failure, outbox, events] = await Promise.all([
    api("/api/mock/failure"),
    api("/api/mock/outbox"),
    api("/api/mock/events"),
  ]);

  const toggle = el("input", {
    type: "checkbox",
    checked: failure.enabled,
    onchange: async (event) => {
      await api("/api/mock/failure", { method: "PUT", body: { enabled: event.target.checked } });
      await refresh();
    },
  });

  mount(root,
    el("section", { class: "card" },
      el("h2", {}, "Имитация внешней системы"),
      el("p", { class: "muted" }, "Сюда приходят webhook о создании и отмене записей. Подпись HMAC-SHA256 проверяется, повтор того же события не создаёт дубль."),
      el("label", { class: "inline" }, toggle, " Имитировать сбой (отвечать 503) — сервис будет повторять отправку"),
    ),
    el("section", { class: "card" },
      el("h2", {}, "Очередь отправки (outbox)"),
      outbox.length ? outboxTable(outbox) : el("p", { class: "muted" }, "Событий пока нет."),
    ),
    el("section", { class: "card" },
      el("h2", {}, "Получено внешней системой"),
      events.length ? events.map(eventItem) : el("p", { class: "muted" }, "Пока ничего не получено."),
    ),
  );
}

function outboxTable(rows) {
  return el("table", {},
    el("thead", {}, el("tr", {}, ["Создано", "Событие", "Статус", "Попыток", "Следующая попытка", "Ошибка"].map((title) => el("th", {}, title)))),
    el("tbody", {}, rows.map((row) => el("tr", {},
      el("td", {}, row.created_at),
      el("td", {}, row.event_type),
      el("td", {}, row.status),
      el("td", {}, row.attempts),
      el("td", {}, row.status === "pending" ? row.next_attempt_at : "—"),
      el("td", {}, row.last_error || "—"),
    ))),
  );
}

function eventItem(event) {
  const data = event.payload.data || {};
  const client = data.client ? `${data.client.first_name} ${data.client.last_name}` : "";
  const calendar = data.calendar ? data.calendar.title : "";
  const summary = [event.received_at, event.event, calendar, data.date, data.time, client].filter(Boolean).join(" · ");
  return el("details", {
    open: opened.has(event.event_id),
    ontoggle: (e) => (e.target.open ? opened.add(event.event_id) : opened.delete(event.event_id)),
  },
    el("summary", {}, summary),
    el("pre", {}, JSON.stringify(event.payload, null, 2)),
  );
}

function safeRefresh() {
  refresh().catch((error) => mount(root, el("p", { class: "error" }, error.message)));
}

safeRefresh();
setInterval(safeRefresh, 3000);
