/* Preb-IA · chat web (paso 9a: portada, código de acceso y paso inicial).
   Sin librerías externas. Todo el texto se inserta con textContent (nunca
   innerHTML), así nada de lo que llega del servidor se ejecuta como código. */
(function () {
  "use strict";

  // sessionStorage: se borra al cerrar la pestaña.
  var STORE = {
    token: "prebia.session_token",
    staff: "prebia.staff_type",
    site: "prebia.site"
  };
  var SCREENS = ["cover", "access", "profile", "chat"];
  var TITLES = {
    cover: "Preb-IA · Asistente de Gestión Humana",
    access: "Código de acceso · Preb-IA",
    profile: "Antes de empezar · Preb-IA",
    chat: "Chat · Preb-IA"
  };
  var config = { staff_types: [], sites: [], whatsapp_url: null, access_code_required: true };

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
    if (name === "chat") { renderChatSummary(); }
    if (moveFocus !== false) {
      // Lleva el foco al título: el lector de pantalla anuncia la pantalla nueva.
      var heading = document.querySelector("#screen-" + name + " h1");
      if (heading) { heading.focus(); }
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
      "Tipo de personal: " + labelOf(config.staff_types, get(STORE.staff)) +
      " · Sede: " + labelOf(config.sites, get(STORE.site));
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

  // --- Inicio -------------------------------------------------------------------
  function init() {
    $("btn-start-web").addEventListener("click", startWebChat);
    $("form-access").addEventListener("submit", submitAccess);
    $("form-profile").addEventListener("submit", submitProfile);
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
