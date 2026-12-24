"use strict";

const root = document.getElementById("app");
const slug = decodeURIComponent(location.pathname.split("/").filter(Boolean).pop() || "");
const state = { user: null, view: null, selected: null, notice: null };

async function load() {
  state.user = await currentUser();
  renderSession(state.user);
  await reloadSchedule();
}

async function reloadSchedule() {
  state.view = await api(`/api/calendars/${encodeURIComponent(slug)}`);
  render();
}

function render() {
  const view = state.view;
  const formatText = view.booking_format === "group"
    ? `Групповые занятия, до ${view.capacity} участников`
    : "Индивидуальная запись";
  mount(root,
    el("section", { class: "card" },
      el("h1", {}, view.title),
      el("p", { class: "muted" }, `${formatText} · ${view.duration_minutes} минут · время указано для пояса ${view.timezone}`),
    ),
    state.notice
      ? el("p", { class: `notice ${state.notice.kind}` },
          state.notice.text,
          state.notice.kind === "success" ? [" ", el("a", { href: "/my" }, "Мои записи")] : null)
      : null,
    el("section", { class: "card" }, el("h2", {}, "Выберите дату и время"), slotsList(view)),
    state.selected ? el("section", { class: "card" }, bookingPanel()) : null,
  );
}

function slotsList(view) {
  if (!view.days.length) return el("p", { class: "muted" }, "Свободного времени для записи пока нет.");
  return el("div", { class: "days" }, view.days.map((day) => el("div", { class: "day" },
    el("h3", {}, formatDate(day.date)),
    el("div", { class: "slots" }, day.slots.map((slot) => slotButton(day.date, slot, view))),
  )));
}

function slotButton(date, slot, view) {
  const isSelected = state.selected && state.selected.date === date && state.selected.time === slot.time;
  let label = slot.time;
  if (slot.mine) label += " · вы записаны";
  else if (slot.free === 0) label += " · мест нет";
  else if (view.booking_format === "group") label += ` · свободно ${slot.free}`;
  return el("button", {
    type: "button",
    class: isSelected ? "slot selected" : slot.mine ? "slot mine" : "slot",
    disabled: slot.mine || slot.free === 0,
    onclick: () => {
      state.selected = { date, time: slot.time };
      state.notice = null;
      render();
    },
  }, label);
}

function bookingPanel() {
  const { date, time } = state.selected;
  const title = el("h2", {}, `Запись: ${formatDate(date)}, ${time}`);
  if (state.user) {
    const button = el("button", {
      type: "button",
      onclick: async () => {
        button.disabled = true;
        await submitBooking();
      },
    }, "Записаться");
    return [
      title,
      el("p", {}, `Вы записываетесь как ${state.user.first_name} ${state.user.last_name} (${state.user.phone}).`),
      button,
    ];
  }
  return [
    title,
    el("p", { class: "muted" }, "Укажите имя, фамилию и телефон — для подтверждения пришлём код."),
    authForm({
      askNames: true,
      submitLabel: "Подтвердить и записаться",
      onSuccess: async (user) => {
        state.user = user;
        renderSession(user);
        await submitBooking();
      },
    }),
  ];
}

async function submitBooking() {
  const { date, time } = state.selected;
  try {
    await api(`/api/calendars/${encodeURIComponent(slug)}/bookings`, { method: "POST", body: { date, time } });
    state.notice = { kind: "success", text: `Вы записаны на ${formatDate(date)}, ${time}.` };
  } catch (error) {
    state.notice = { kind: "error", text: error.message };
  }
  state.selected = null;
  // Перечитываем расписание: число свободных мест могло измениться.
  await reloadSchedule();
}

load().catch((error) => mount(root, el("p", { class: "error" }, error.message)));
