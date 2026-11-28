"use strict";

// A stale dashboard hash such as #/assignments must never appear on the login page.
if (window.location.hash) {
  window.history.replaceState(null, "", window.location.pathname + window.location.search);
}

const form = document.getElementById("login-form");
const errorBox = document.getElementById("login-error");
const submit = document.getElementById("login-submit");
const password = document.getElementById("password");
const toggle = document.getElementById("toggle-password");

toggle.addEventListener("click", () => {
  const showing = password.type === "text";
  password.type = showing ? "password" : "text";
  toggle.textContent = showing ? "显示" : "隐藏";
  password.focus();
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  errorBox.hidden = true;
  submit.disabled = true;
  submit.querySelector("span").textContent = "正在验证…";
  try {
    const res = await fetch("api/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        password: password.value,
      }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || "登录失败");
    }
    window.location.replace("./");
  } catch (err) {
    errorBox.textContent = err.message || "网络异常，请重试";
    errorBox.hidden = false;
    password.select();
  } finally {
    submit.disabled = false;
    submit.querySelector("span").textContent = "登录";
  }
});
