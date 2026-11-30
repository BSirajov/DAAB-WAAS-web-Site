/**
 * Loads a CSRF token and math CAPTCHA for public mail forms.
 */
(function (root) {
  "use strict";

  function byId(id) {
    return document.getElementById(id);
  }

  function endpointFromForm(form) {
    if (!form) return "mail-csrf.php";
    var action = form.getAttribute("action") || "";
    if (action.indexOf("mail-complex-topics") !== -1) return "mail-csrf.php";
    if (action.indexOf("mail-feedback") !== -1) return "mail-csrf.php";
    return "mail-csrf.php";
  }

  function load(opts) {
    opts = opts || {};
    var form = byId(opts.formId || "");
    var tokenInput = byId(opts.tokenId || "csrf-token");
    var questionEl = byId(opts.questionId || "captcha-question");
    var answerInput = byId(opts.answerId || "captcha-answer");
    var startedInput = byId(opts.startedId || "form-started");
    var endpoint = opts.endpoint || endpointFromForm(form);
    var formKind = opts.form || "membership";

    if (startedInput && !startedInput.value) {
      startedInput.value = String(Date.now());
    }

    return fetch(endpoint + "?form=" + encodeURIComponent(formKind), {
      method: "GET",
      credentials: "same-origin",
      headers: { Accept: "application/json" },
      cache: "no-store"
    })
      .then(function (response) {
        if (!response.ok) throw new Error("csrf");
        return response.json();
      })
      .then(function (data) {
        if (!data || !data.ok || !data.csrf_token) throw new Error("csrf");
        if (tokenInput) tokenInput.value = data.csrf_token;
        if (questionEl) {
          questionEl.textContent = data.captcha_question || "";
        }
        if (answerInput) answerInput.value = "";
        return data;
      });
  }

  function bindRefresh(opts) {
    var button = byId(opts.refreshId || "captcha-refresh");
    if (!button || button.getAttribute("data-daab-captcha-bound") === "1") return;
    button.setAttribute("data-daab-captcha-bound", "1");
    button.addEventListener("click", function () {
      button.disabled = true;
      load(opts).finally(function () {
        button.disabled = false;
      });
    });
  }

  function prepare(opts) {
    bindRefresh(opts);
    return load(opts).catch(function () {
      var questionEl = byId(opts.questionId || "captcha-question");
      if (questionEl) questionEl.textContent = "—";
    });
  }

  root.DAAB_MAIL_GUARD = {
    prepare: prepare,
    refresh: load
  };
})(typeof globalThis !== "undefined" ? globalThis : this);
