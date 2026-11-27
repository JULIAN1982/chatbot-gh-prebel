/* Preb-IA · chat web: portada, código de acceso, paso inicial y conversación.
   Sin librerías externas. Todo el texto se inserta con textContent (nunca
   innerHTML), así nada de lo que llega del servidor se ejecuta como código. */
(function () {
  "use strict";

  // sessionStorage: se borra al cerrar la pestaña.
  var STORE = {
    token: "prebia.session_token",
    staff: "prebia.staff_type",
    site: "prebia.site",
    transcript: "prebia.transcript"
  };
  var SCREENS = ["cover", "access", "profile", "chat"];
  var TITLES = {
    cover: "Preb-IA · Asistente de Gestión Humana",
    access: "Código de acceso · Preb-IA",
    profile: "Antes de empezar · Preb-IA",
    chat: "Chat · Preb-IA"
  };
  var config = {
    staff_types: [], sites: [], whatsapp_url: null, access_code_required: true,
    welcome: "", quick_actions: []
  };

  function $(id) { return document.getElementById(id); }
  function get(key) { try { return sessionStorage.getItem(key); } catch (e) { return null; } }
  function set(key, value) { try { sessionStorage.setItem(key, value); } catch (e) { /* modo privado */ } }

  // --- Navegación entre pantallas ------------------------------------------
  function show(name, moveFocus) {
    SCREENS.forEach(function (screen) {
      $("screen-" + screen).hidden = screen !== name;
    });
    document.title = TITLES[name];
    if (name === "profile") { fillProfileForm(); }
    if (name === "chat") { renderChatSummary(); startChat(); }
    if (moveFocus !== false) {
      // Lleva el foco al título: el lector de pantalla anuncia la pantalla nueva.
      var heading = document.querySelector("#screen-" + name + " h1");
      if (name === "chat") { $("chat-input").focus(); }
      else if (heading) { heading.focus(); }
    }
    window.scrollTo(0, 0);
  }

  function initialScreen() {
    if (!get(STORE.token)) { return "cover"; }
    if (!get(STORE.staff) || !get(STORE.site)) { return "profile"; }
    return "chat";
  }

  // --- Opciones del paso inicial -------------------------------------------
  function buildOptions(containerId, name, options) {
    var container = $(containerId);
    container.textContent = "";
    options.forEach(function (option) {
      var label = document.createElement("label");
      label.className = "choice";
      var input = document.createElement("input");
      input.type = "radio";
      input.name = name;
      input.value = option.value;
      input.required = true;
      var text = document.createElement("span");
      text.textContent = option.label;
      label.appendChild(input);
      label.appendChild(text);
      container.appendChild(label);
    });
  }

  function fillProfileForm() {
    ["staff_type", "site"].forEach(function (name) {
      var saved = get(name === "staff_type" ? STORE.staff : STORE.site);
      var inputs = document.querySelectorAll('input[name="' + name + '"]');
      Array.prototype.forEach.call(inputs, function (input) { input.checked = input.value === saved; });
    });
  }

  function labelOf(options, value) {
    for (var i = 0; i < options.length; i++) {
      if (options[i].value === value) { return options[i].label; }
    }
    return value;
  }

  function renderChatSummary() {
    $("chat-summary").textContent =
      labelOf(config.staff_types, get(STORE.staff)) +
      " · Sede " + labelOf(config.sites, get(STORE.site));
  }

  // --- Código de acceso ------------------------------------------------------
  // Pide una sesión al servidor. Sin código (demo abierta) se envía vacío.
  function requestSession(code) {
    return fetch("api/web/session", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ access_code: code || "" })
    }).then(function (response) {
      return response.json().catch(function () { return {}; }).then(function (data) {
        if (!response.ok) { throw new Error(data.detail || "No se pudo validar el código. Inténtalo de nuevo."); }
        set(STORE.token, data.session_token);
        return data;
      });
    });
  }

  function connectionMessage(error) {
    return error instanceof TypeError
      ? "No hay conexión con el servidor. Revisa tu internet e inténtalo de nuevo."
      : error.message;
  }

  function startWebChat() {
    if (get(STORE.token)) { show(initialScreen()); return; }
    if (config.access_code_required) { show("access"); return; }
    // Demo sin código: se crea la sesión directamente.
    var button = $("btn-start-web");
    button.disabled = true;
    requestSession("")
      .then(function () { show(initialScreen()); })
      .catch(function (error) { window.alert(connectionMessage(error)); })
      .then(function () { button.disabled = false; });
  }
  function setError(id, message, input) {
    $(id).textContent = message || "";
    if (input) { input.setAttribute("aria-invalid", message ? "true" : "false"); }
  }

  function submitAccess(event) {
    event.preventDefault();
    var input = $("access-code");
    var button = $("btn-access");
    var code = input.value.trim();
    if (!code) {
      setError("access-error", "Escribe el código de acceso.", input);
      input.focus();
      return;
    }
    setError("access-error", "", input);
    button.disabled = true;
    button.setAttribute("aria-busy", "true");

    requestSession(code)
      .then(function () {
        input.value = "";
        show(get(STORE.staff) && get(STORE.site) ? "chat" : "profile");
      })
      .catch(function (error) {
        setError("access-error", connectionMessage(error), input);
        input.focus();
        input.select();
      })
      .then(function () {
        button.disabled = false;
        button.removeAttribute("aria-busy");
      });
  }

  // --- Paso inicial -----------------------------------------------------------
  function submitProfile(event) {
    event.preventDefault();
    var staff = document.querySelector('input[name="staff_type"]:checked');
    var site = document.querySelector('input[name="site"]:checked');
    setError("staff-error", staff ? "" : "Elige tu tipo de personal.");
    setError("site-error", site ? "" : "Elige tu sede.");
    if (!staff || !site) {
      var first = document.querySelector('input[name="' + (!staff ? "staff_type" : "site") + '"]');
      if (first) { first.focus(); }
      return;
    }
    set(STORE.staff, staff.value);
    set(STORE.site, site.value);
    show("chat");
  }

  // --- Chat (paso 9b) -----------------------------------------------------------
  var MAX_SAVED_MESSAGES = 60;
  var sending = false;

  function loadTranscript() {
    try { return JSON.parse(get(STORE.transcript) || "[]"); } catch (e) { return []; }
  }
  function saveTranscript(items) {
    set(STORE.transcript, JSON.stringify(items.slice(-MAX_SAVED_MESSAGES)));
  }

  // Markdown → HTML limpio. DOMPurify quita todo lo que pueda ejecutar código
  // y devuelve nodos (no texto HTML), así no se usa innerHTML.
  function markdownToFragment(markdown) {
    if (!window.marked || !window.DOMPurify) {
      var fallback = document.createDocumentFragment();
      var p = document.createElement("p");
      p.textContent = markdown;
      fallback.appendChild(p);
      return fallback;
    }
    var html = window.marked.parse(markdown, { gfm: true, breaks: true });
    var fragment = window.DOMPurify.sanitize(html, {
      RETURN_DOM_FRAGMENT: true,
      FORBID_TAGS: ["style", "img", "form", "input", "button", "textarea", "select", "iframe"],
      FORBID_ATTR: ["style"]
    });
    // Tablas anchas: se desplazan de lado sin romper la burbuja.
    Array.prototype.forEach.call(fragment.querySelectorAll("table"), function (table) {
      var wrap = document.createElement("div");
      wrap.className = "table-wrap";
      wrap.tabIndex = 0;
      wrap.setAttribute("role", "region");
      wrap.setAttribute("aria-label", "Tabla");
      table.parentNode.insertBefore(wrap, table);
      wrap.appendChild(table);
    });
    return fragment;
  }

  function setupSanitizer() {
    if (!window.DOMPurify) { return; }
    // Los enlaces de las respuestas se abren en otra pestaña, de forma segura.
    window.DOMPurify.addHook("afterSanitizeAttributes", function (node) {
      if (node.tagName === "A" && node.getAttribute("href")) {
        node.setAttribute("target", "_blank");
        node.setAttribute("rel", "noopener noreferrer");
      }
    });
  }

  function hiddenLabel(text) {
    var span = document.createElement("span");
    span.className = "visually-hidden";
    span.textContent = text;
    return span;
  }

  function renderMessage(item) {
    var row = document.createElement("div");
    row.className = "msg msg--" + (item.role === "user" ? "user" : "bot");
    var bubble = document.createElement("div");
    bubble.className = "msg__bubble";

    if (item.role === "user") {
      bubble.appendChild(hiddenLabel("Tú: "));
      bubble.appendChild(document.createTextNode(item.text));
      row.appendChild(bubble);
    } else {
      var avatar = document.createElement("img");
      avatar.className = "msg__avatar";
      avatar.src = "img/avatar.svg";
      avatar.alt = "";
      row.appendChild(avatar);
      bubble.appendChild(hiddenLabel("Preb-IA: "));

      if (item.category) {
        var tag = document.createElement("span");
        tag.className = "msg__tag";
        tag.appendChild(hiddenLabel("Categoría: "));
        tag.appendChild(document.createTextNode(item.category.label));
        bubble.appendChild(tag);
      }

      var body = document.createElement("div");
      body.className = "msg__body";
      body.appendChild(markdownToFragment(item.text));
      bubble.appendChild(body);

      if (item.notice) {
        var notice = document.createElement("p");
        notice.className = "msg__notice";
        notice.textContent = item.notice;
        bubble.appendChild(notice);
      }

      if (item.sources && item.sources.length) {
        var details = document.createElement("details");
        details.className = "msg__source";
        var summary = document.createElement("summary");
        summary.textContent = "Fuente oficial";
        details.appendChild(summary);
        var list = document.createElement("ul");
        item.sources.forEach(function (source) {
          var li = document.createElement("li");
          li.textContent = source;
          list.appendChild(li);
        });
        details.appendChild(list);
        bubble.appendChild(details);
      }
      row.appendChild(bubble);
    }
    $("chat-log").appendChild(row);
    scrollToBottom();
  }

  function scrollToBottom() {
    var log = $("chat-log");
    log.scrollTop = log.scrollHeight;
  }

  function addMessage(item) {
    var items = loadTranscript();
    items.push(item);
    saveTranscript(items);
    renderMessage(item);
  }

  function renderQuickActions(actions) {
    var list = $("quick-actions");
    list.textContent = "";
    (actions || []).forEach(function (label) {
      var li = document.createElement("li");
      var button = document.createElement("button");
      button.type = "button";
      button.className = "quick__btn";
      button.textContent = label;
      button.addEventListener("click", function () { sendMessage(label); });
      li.appendChild(button);
      list.appendChild(li);
    });
  }

  function startChat() {
    var log = $("chat-log");
    if (log.childElementCount) { return; } // Ya está dibujado.
    var items = loadTranscript();
    if (!items.length && config.welcome) {
      items = [{ role: "bot", text: config.welcome }];
      saveTranscript(items);
    }
    items.forEach(renderMessage);
    renderQuickActions(config.quick_actions);
  }

  function setSending(value) {
    sending = value;
    $("btn-send").disabled = value;
    $("btn-send").setAttribute("aria-busy", value ? "true" : "false");
    Array.prototype.forEach.call(document.querySelectorAll(".quick__btn"), function (b) { b.disabled = value; });
    $("typing").hidden = !value;
    $("chat-status").textContent = value ? "Preb-IA está escribiendo…" : "";
    if (value) { scrollToBottom(); }
  }

  function sessionExpired(message) {
    try { sessionStorage.removeItem(STORE.token); } catch (e) { /* sin acceso */ }
    window.alert(message);
    show(config.access_code_required ? "access" : "cover");
  }

  function sendMessage(text) {
    text = (text || "").trim();
    var input = $("chat-input");
    if (!text || sending) { return; }
    setError("chat-error", "", null);
    addMessage({ role: "user", text: text });
    input.value = "";
    autoResize();
    setSending(true);

    fetch("api/web/chat", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "Authorization": "Bearer " + (get(STORE.token) || "")
      },
      body: JSON.stringify({ message: text, staff_type: get(STORE.staff), site: get(STORE.site) })
    })
      .then(function (response) {
        return response.json().catch(function () { return {}; }).then(function (data) {
          if (response.status === 401) {
            var expired = new Error(data.detail || "Tu sesión expiró. Vuelve a entrar.");
            expired.expired = true;
            throw expired;
          }
          if (!response.ok) { throw new Error("No pude enviar tu mensaje. Inténtalo de nuevo."); }
          return data;
        });
      })
      .then(function (data) {
        addMessage({
          role: "bot",
          text: data.answer,
          notice: data.notice,
          category: data.category,
          sources: data.sources
        });
      })
      .catch(function (error) {
        if (error.expired) { sessionExpired(error.message); return; }
        // El mensaje no se perdió: vuelve a la caja para reintentar.
        input.value = text;
        autoResize();
        var items = loadTranscript();
        items.pop();
        saveTranscript(items);
        var log = $("chat-log");
        if (log.lastElementChild) { log.removeChild(log.lastElementChild); }
        setError("chat-error", connectionMessage(error), null);
      })
      .then(function () {
        setSending(false);
        input.focus();
      });
  }

  function autoResize() {
    var input = $("chat-input");
    input.style.height = "auto";
    input.style.height = Math.min(input.scrollHeight, 144) + "px";
  }

  function setupComposer() {
    var input = $("chat-input");
    $("form-chat").addEventListener("submit", function (event) {
      event.preventDefault();
      sendMessage(input.value);
    });
    input.addEventListener("keydown", function (event) {
      // Enter envía; Shift + Enter hace una nueva línea.
      if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        sendMessage(input.value);
      }
    });
    input.addEventListener("input", autoResize);
  }

  // --- Inicio -------------------------------------------------------------------
  function init() {
    $("btn-start-web").addEventListener("click", startWebChat);
    $("form-access").addEventListener("submit", submitAccess);
    $("form-profile").addEventListener("submit", submitProfile);
    setupComposer();
    setupSanitizer();
    Array.prototype.forEach.call(document.querySelectorAll("[data-go]"), function (button) {
      button.addEventListener("click", function () { show(button.getAttribute("data-go")); });
    });

    fetch("api/web/config")
      .then(function (response) { return response.json(); })
      .then(function (data) {
        config = data;
        buildOptions("staff-options", "staff_type", data.staff_types);
        buildOptions("site-options", "site", data.sites);
        if (!data.access_code_required) {
          // Texto del paso 1 cuando la demo no pide código.
          var step = $("step-enter");
          step.textContent = "";
          var strong = document.createElement("strong");
          strong.textContent = "Entra";
          step.appendChild(strong);
          step.appendChild(document.createTextNode(" con el botón \u00abChatear aquí\u00bb o por WhatsApp."));
        }
        if (data.whatsapp_url) {
          var link = $("btn-whatsapp");
          link.href = data.whatsapp_url;
          link.hidden = false;
        }
        show(initialScreen(), false);
      })
      .catch(function () {
        show("cover", false);
      });
  }

  document.addEventListener("DOMContentLoaded", init);
})();
