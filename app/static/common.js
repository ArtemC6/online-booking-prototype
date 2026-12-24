"use strict";

const WEEKDAYS = ["Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье"];

/** JSON-запрос к API. Сессия — в HttpOnly-cookie, браузер отправляет её сам. */
async function api(path, { method = "GET", body } = {}) {
  const init = { method, headers: {} };
  if (body !== undefined) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(body);
  }
  const response = await fetch(path, init);
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const error = new Error(errorText(data, response.status));
    error.status = response.status;
    throw error;
  }
  return data;
}

function errorText(data, status) {
  const detail = data && data.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map((item) => String(item.msg).replace(/^Value error, /, "")).join("; ");
  }
  return `Ошибка сервера (${status})`;
}

/** Создаёт DOM-элемент. Текст вставляется как текст, не как HTML, — без XSS через имена клиентов. */
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value == null || value === false) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "class") node.className = value;
    else node.setAttribute(key, value === true ? "" : String(value));
  }
  for (const child of children.flat()) {
    if (child == null || child === false) continue;
    node.append(child instanceof Node ? child : String(child));
  }
  return node;
}

/** Заменяет содержимое контейнера, пропуская пустые элементы. */
function mount(container, ...children) {
  container.replaceChildren(...children.flat().filter((child) => child != null && child !== false));
}

function field(label, input) {
  return el("label", {}, label, input);
}

function formatDate(isoDate) {
  const [year, month, day] = isoDate.split("-").map(Number);
  return new Date(year, month - 1, day).toLocaleDateString("ru-RU", {
    weekday: "short",
    day: "numeric",
    month: "long",
  });
}

async function currentUser() {
  try {
    return await api("/api/auth/me");
  } catch (error) {
    if (error.status === 401) return null;
    throw error;
  }
}

function renderSession(user) {
  const box = document.getElementById("session");
  if (!user) {
    box.replaceChildren();
    return;
  }
  const logout = el("button", {
    type: "button",
    class: "link",
    onclick: async () => {
      await api("/api/auth/logout", { method: "POST" });
      location.reload();
    },
  }, "Выйти");
  box.replaceChildren(`${user.first_name} ${user.last_name} · ${user.phone} `, logout);
}

/**
 * Вход/регистрация по телефону в два шага: «получить код» → «подтвердить».
 * askNames — спрашивать имя и фамилию (нужны при первом входе с номером).
 */
function authForm({ askNames = false, askBusiness = false, submitLabel = "Войти", onSuccess }) {
  const firstName = el("input", { name: "first_name", autocomplete: "given-name", required: askNames });
  const lastName = el("input", { name: "last_name", autocomplete: "family-name", required: askNames });
  const business = el("input", { name: "business", placeholder: "Необязательно" });
  const phone = el("input", { name: "phone", type: "tel", autocomplete: "tel", placeholder: "+7 999 123-45-67", required: true });
  const code = el("input", { name: "code", inputmode: "numeric", maxlength: 6, placeholder: "0000" });
  const codeRow = el("label", { hidden: true }, "Код из SMS (тестовый код — 0000)", code);
  const button = el("button", { type: "submit" }, "Получить код");
  const error = el("p", { class: "error" });
  let codeRequested = false;

  const form = el("form", { class: "stack" },
    askNames ? [field("Имя", firstName), field("Фамилия", lastName)] : null,
    askBusiness ? field("Название бизнеса", business) : null,
    field("Телефон", phone),
    codeRow,
    button,
    error,
  );

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    error.textContent = "";
    button.disabled = true;
    try {
      if (!codeRequested) {
        const result = await api("/api/auth/request-code", { method: "POST", body: { phone: phone.value } });
        phone.value = result.phone;
        phone.readOnly = true;
        codeRequested = true;
        codeRow.hidden = false;
        code.required = true;
        code.focus();
        button.textContent = submitLabel;
      } else {
        const user = await api("/api/auth/verify", {
          method: "POST",
          body: {
            phone: phone.value,
            code: code.value,
            first_name: askNames ? firstName.value : null,
            last_name: askNames ? lastName.value : null,
          },
        });
        await onSuccess(user, { businessName: business.value.trim() });
      }
    } catch (e) {
      error.textContent = e.message;
    } finally {
      button.disabled = false;
    }
  });
  return form;
}
