"use strict";

const root = document.getElementById("app");
// Название бизнеса из формы регистрации подставляется в первую настройку календаря.
let pendingBusinessName = "";

async function start() {
  const user = await currentUser();
  renderSession(user);
  if (!user) {
    showAuth();
    return;
  }
  let calendar = null;
  try {
    calendar = await api("/api/admin/calendar");
  } catch (error) {
    if (error.status !== 404) throw error;
  }
  mount(root,
    calendar ? linkCard(calendar) : null,
    scheduleCard(calendar),
    calendar ? await bookingsCard() : null,
  );
}

function showAuth() {
  mount(root,
    el("section", { class: "card" },
      el("h2", {}, "Регистрация администратора"),
      authForm({
        askNames: true,
        askBusiness: true,
        submitLabel: "Зарегистрироваться",
        onSuccess: (user, extra) => {
          pendingBusinessName = extra.businessName;
          return start();
        },
      }),
    ),
    el("section", { class: "card" },
      el("h2", {}, "Уже регистрировались? Вход"),
      authForm({ submitLabel: "Войти", onSuccess: () => start() }),
    ),
  );
}

function linkCard(calendar) {
  const url = location.origin + calendar.public_path;
  const status = el("span", { class: "muted" });
  const copy = el("button", {
    type: "button",
    onclick: async () => {
      try {
        await navigator.clipboard.writeText(url);
        status.textContent = "Скопировано";
      } catch {
        status.textContent = "Скопируйте ссылку вручную";
      }
    },
  }, "Скопировать");
  return el("section", { class: "card" },
    el("h2", {}, "Ссылка для записи клиентов"),
    el("p", {}, el("a", { href: url, target: "_blank", rel: "noopener" }, url)),
    el("p", {}, copy, " ", status),
  );
}

function scheduleCard(calendar) {
  const isNew = !calendar;
  const savedDays = new Map((calendar ? calendar.working_days : []).map((day) => [day.weekday, day]));
  const format = calendar ? calendar.booking_format : "individual";

  const business = el("input", { value: calendar ? calendar.business_name || "" : pendingBusinessName, placeholder: "Необязательно" });
  const individual = el("input", { type: "radio", name: "format", value: "individual", checked: format === "individual" });
  const group = el("input", { type: "radio", name: "format", value: "group", checked: format === "group" });
  const capacity = el("input", {
    type: "number",
    min: 2,
    max: 500,
    value: calendar && calendar.booking_format === "group" ? calendar.capacity : 10,
  });
  const capacityRow = field("Максимум участников в группе", capacity);
  const syncCapacity = () => { capacityRow.hidden = !group.checked; };
  individual.addEventListener("change", syncCapacity);
  group.addEventListener("change", syncCapacity);
  syncCapacity();

  const timezone = el("input", {
    value: calendar ? calendar.timezone : Intl.DateTimeFormat().resolvedOptions().timeZone || "Europe/Moscow",
  });

  // Для нового календаря по умолчанию — будни с 10:00 до 19:00.
  const days = WEEKDAYS.map((name, weekday) => {
    const saved = savedDays.get(weekday);
    const enabled = el("input", { type: "checkbox", checked: saved ? true : isNew && weekday < 5 });
    const start = el("input", { type: "time", value: saved ? saved.start : "10:00" });
    const end = el("input", { type: "time", value: saved ? saved.end : "19:00" });
    const row = el("tr", {},
      el("td", {}, el("label", { class: "inline" }, enabled, " ", name)),
      el("td", {}, start),
      el("td", {}, end),
    );
    return { weekday, enabled, start, end, row };
  });

  const error = el("p", { class: "error" });
  const saveButton = el("button", { type: "submit" }, isNew ? "Сохранить и получить ссылку" : "Сохранить");

  const form = el("form", { class: "stack" },
    field("Название бизнеса", business),
    el("fieldset", {},
      el("legend", {}, "Формат записи (занятие — 60 минут)"),
      el("label", { class: "inline" }, individual, " Индивидуальный — один клиент на время"),
      el("label", { class: "inline" }, group, " Групповой — несколько клиентов"),
      capacityRow,
    ),
    el("table", { class: "schedule" },
      el("thead", {}, el("tr", {}, el("th", {}, "Рабочий день"), el("th", {}, "С"), el("th", {}, "До"))),
      el("tbody", {}, days.map((day) => day.row)),
    ),
    field("Часовой пояс расписания", timezone),
    saveButton,
    error,
  );

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    error.textContent = "";
    const body = {
      business_name: business.value.trim() || null,
      booking_format: group.checked ? "group" : "individual",
      capacity: group.checked ? Number(capacity.value) : 1,
      timezone: timezone.value.trim(),
      working_days: days
        .filter((day) => day.enabled.checked)
        .map((day) => ({ weekday: day.weekday, start: day.start.value, end: day.end.value })),
    };
    if (!body.working_days.length) {
      error.textContent = "Отметьте хотя бы один рабочий день";
      return;
    }
    saveButton.disabled = true;
    try {
      await api("/api/admin/calendar", { method: "PUT", body });
      pendingBusinessName = "";
      await start();
    } catch (e) {
      error.textContent = e.message;
      saveButton.disabled = false;
    }
  });

  return el("section", { class: "card" }, el("h2", {}, isNew ? "Настройка расписания" : "Расписание"), form);
}

async function bookingsCard() {
  const bookings = await api("/api/admin/bookings");
  const content = bookings.length
    ? el("table", {},
        el("thead", {}, el("tr", {}, ["Дата", "Время", "Клиент", "Телефон", "Занято мест"].map((title) => el("th", {}, title)))),
        el("tbody", {}, bookings.map((booking) => el("tr", {},
          el("td", {}, formatDate(booking.date)),
          el("td", {}, booking.time),
          el("td", {}, `${booking.client.first_name} ${booking.client.last_name}`),
          el("td", {}, booking.client.phone),
          el("td", {}, `${booking.calendar.booked} из ${booking.calendar.capacity}`),
        ))),
      )
    : el("p", { class: "muted" }, "Записей пока нет. Отправьте клиентам ссылку выше.");
  return el("section", { class: "card" }, el("h2", {}, "Ближайшие записи"), content);
}

start().catch((error) => mount(root, el("p", { class: "error" }, error.message)));
