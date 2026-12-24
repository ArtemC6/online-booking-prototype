"use strict";

const root = document.getElementById("app");

async function start() {
  const user = await currentUser();
  renderSession(user);
  if (!user) {
    mount(root, el("section", { class: "card" },
      el("h2", {}, "Вход в личный кабинет"),
      el("p", { class: "muted" }, "Введите номер телефона, с которым записывались."),
      authForm({ submitLabel: "Войти", onSuccess: () => start() }),
    ));
    return;
  }
  const bookings = await api("/api/my/bookings");
  mount(root, el("section", { class: "card" },
    el("h2", {}, "Мои записи"),
    bookings.length
      ? bookingsTable(bookings)
      : el("p", { class: "muted" }, "Записей пока нет. Чтобы записаться, откройте ссылку, которую дал администратор."),
  ));
}

function statusText(booking) {
  if (booking.status === "cancelled") return "Отменена";
  return booking.can_cancel ? "Активна" : "Прошла";
}

function bookingsTable(bookings) {
  return el("table", {},
    el("thead", {}, el("tr", {}, ["Дата", "Время", "Где", "Формат", "Статус", ""].map((title) => el("th", {}, title)))),
    el("tbody", {}, bookings.map((booking) => el("tr", { class: booking.status === "cancelled" ? "muted" : null },
      el("td", {}, formatDate(booking.date)),
      el("td", {}, booking.time),
      el("td", {}, el("a", { href: `/c/${encodeURIComponent(booking.calendar.slug)}` }, booking.calendar.title)),
      el("td", {}, booking.calendar.booking_format === "group" ? "Группа" : "Индивидуально"),
      el("td", {}, statusText(booking)),
      el("td", {}, booking.can_cancel
        ? el("button", { type: "button", onclick: () => cancel(booking) }, "Отменить")
        : null),
    ))),
  );
}

async function cancel(booking) {
  if (!confirm(`Отменить запись на ${formatDate(booking.date)}, ${booking.time}?`)) return;
  try {
    await api(`/api/my/bookings/${booking.id}/cancel`, { method: "POST" });
  } catch (error) {
    alert(error.message);
  }
  await start();
}

start().catch((error) => mount(root, el("p", { class: "error" }, error.message)));
