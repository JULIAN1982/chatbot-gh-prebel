"""Pruebas del canal web (paso 9a). No leen el .env: usan una configuración
de prueba. No llaman al modelo.
"""

import re
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.channels import web
from app.config import Settings, get_settings

STATIC = Path(__file__).parent.parent / "app" / "static"


def make_settings(**overrides) -> Settings:
    values = dict(
        llm_base_url="http://modelo.test", llm_api_key="k", llm_model="m",
        web_access_code="codigo-prueba", user_id_salt="sal-prueba",
        whatsapp_public_number="57 300 000 0000",
    )
    values.update(overrides)
    return Settings(_env_file=None, **values)


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(web.router)
    app.dependency_overrides[get_settings] = lambda: make_settings()
    web.limiter.reset("testclient")
    web.message_counter.reset()
    return TestClient(app)


# --- Configuración de la portada ----------------------------------------------

def test_config_has_options_and_whatsapp_link(client):
    data = client.get("/api/web/config").json()
    assert data["whatsapp_url"] == "https://wa.me/573000000000?text=Hola"
    assert [o["label"] for o in data["staff_types"]] == ["Operativo", "Impulso y mercado", "Administrativo", "Practicante"]
    assert [o["label"] for o in data["sites"]] == ["Productora", "Comercial", "Rionegro", "Fuera de sede"]


def test_whatsapp_button_hidden_without_number(client):
    client.app.dependency_overrides[get_settings] = lambda: make_settings(whatsapp_public_number="")
    assert client.get("/api/web/config").json()["whatsapp_url"] is None


# --- Código de acceso -------------------------------------------------------------

def test_right_code_gives_signed_session(client):
    response = client.post("/api/web/session", json={"access_code": " codigo-prueba "})
    assert response.status_code == 200
    token = response.json()["session_token"]
    assert web.verify_session_token(token, "sal-prueba")
    assert web.verify_session_token(token, "otra-sal") is None


def test_wrong_code_is_rejected(client):
    response = client.post("/api/web/session", json={"access_code": "otro"})
    assert response.status_code == 401
    assert "no es correcto" in response.json()["detail"]


def test_too_many_wrong_codes_are_blocked(client):
    for _ in range(web.MAX_FAILED_ATTEMPTS):
        client.post("/api/web/session", json={"access_code": "otro"})
    response = client.post("/api/web/session", json={"access_code": "codigo-prueba"})
    assert response.status_code == 429
    web.limiter.reset("testclient")


def test_without_access_code_the_session_is_given_directly(client):
    client.app.dependency_overrides[get_settings] = lambda: make_settings(web_access_code="")
    assert client.get("/api/web/config").json()["access_code_required"] is False
    response = client.post("/api/web/session", json={})
    assert response.status_code == 200
    assert web.verify_session_token(response.json()["session_token"], "sal-prueba")


def test_with_access_code_it_is_required(client):
    assert client.get("/api/web/config").json()["access_code_required"] is True
    assert client.post("/api/web/session", json={}).status_code == 401


def test_missing_salt_is_reported(client):
    client.app.dependency_overrides[get_settings] = lambda: make_settings(user_id_salt="")
    assert client.post("/api/web/session", json={"access_code": "x"}).status_code == 503


def test_env_example_leaves_whatsapp_number_empty():
    env = (Path(__file__).parent.parent / ".env.example").read_text(encoding="utf-8")
    assert re.search(r"(?m)^WHATSAPP_PUBLIC_NUMBER=$", env)


def test_radio_circles_do_not_shrink():
    css = (STATIC / "css" / "preb-ia.css").read_text(encoding="utf-8")
    assert re.search(r"\.choice input \{[^}]*flex: none", css)


@pytest.mark.parametrize("token", ["", "abc", "a" * 32 + "." + "b" * 32, "../../etc"])
def test_forged_tokens_are_rejected(token):
    assert web.verify_session_token(token, "sal-prueba") is None


# --- Archivos de la página ------------------------------------------------------

def test_static_files_do_not_load_anything_from_internet():
    """Sin CDN: todo debe funcionar on-premise sin salida a internet."""
    for path in [STATIC / "index.html", *STATIC.glob("css/*.css"), *STATIC.glob("js/*.js")]:
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"""(src|href)\s*=\s*["']https?://""", text), path
        assert "url(http" not in text and "@import" not in text, path
        assert "fonts.googleapis" not in text, path


def test_fonts_and_avatar_are_local():
    for weight in (400, 500, 700):
        assert (STATIC / "fonts" / f"roboto-latin-{weight}-normal.woff2").stat().st_size > 10_000
    assert (STATIC / "fonts" / "OFL.txt").exists()  # Licencia de Roboto.
    assert "<svg" in (STATIC / "img" / "avatar.svg").read_text(encoding="utf-8")


def test_page_has_required_texts_and_accessibility_basics():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    for text in ("Hola, soy Preb-IA", "Así funciona", "Chatear aquí", "Escribir por WhatsApp", 'lang="es-CO"'):
        assert text in html
    assert html.count("<legend>") == 2 and 'role="alert"' in html
    assert ".innerHTML" not in (STATIC / "js" / "app.js").read_text(encoding="utf-8")


# --- Chat (paso 9b) -----------------------------------------------------------------

from app.brain.assistant import Assistant  # noqa: E402
from app.channels.deps import get_assistant  # noqa: E402
from app.storage.history import HistoryStore  # noqa: E402
from tests.test_brain import FakeLLM, block  # noqa: E402


@pytest.fixture
def chat_client(client, tmp_path):
    fake = FakeLLM("**Requisitos:**\n\n| A | B |\n|---|---|\n| 1 | 2 |\n" + block(
        fuente="Creditos_Prebel_20260310.md → Vivienda; Vinculación_y_nomina_20260310.md → 2. Cesantías"))
    assistant = Assistant(llm=fake, history=HistoryStore(tmp_path / "h.db"), user_id_salt="sal-prueba")
    client.app.dependency_overrides[get_assistant] = lambda: assistant
    token = client.post("/api/web/session", json={"access_code": "codigo-prueba"}).json()["session_token"]
    client.headers["Authorization"] = f"Bearer {token}"
    client.fake = fake
    return client


def test_config_includes_welcome_and_quick_actions(client):
    data = client.get("/api/web/config").json()
    assert data["welcome"].startswith("¡Hola! Soy Preb-IA")
    assert data["quick_actions"] == ["Nómina", "Créditos", "Auxilios", "Mi BP", "Hablar con alguien"]


def test_chat_returns_markdown_category_notice_and_readable_sources(chat_client):
    data = chat_client.post("/api/web/chat", json={
        "message": "¿Cesantías?", "staff_type": "administrativo", "site": "comercial"}).json()
    assert "| A | B |" in data["answer"]  # La web conserva las tablas.
    assert data["category"] == {"value": "vinculacion_y_nomina", "label": "Vinculación y nómina"}
    assert data["notice"].startswith("Este chatbot de Gestión Humana")
    assert data["sources"] == ["Créditos (10/03/2026) → Vivienda", "Vinculación y nómina (10/03/2026) → 2. Cesantías"]
    assert "tipo_personal: administrativo" in chat_client.fake.last_messages[-1]["content"]


def test_menu_has_no_category_and_brings_quick_actions(chat_client):
    data = chat_client.post("/api/web/chat", json={"message": "hola"}).json()
    assert data["category"] is None and data["notice"] is None
    assert data["quick_actions"]


def test_chat_remembers_the_conversation_of_the_session(chat_client):
    chat_client.post("/api/web/chat", json={"message": "¿Cesantías?"})
    chat_client.post("/api/web/chat", json={"message": "¿Y cuánto tarda?"})
    assert len(chat_client.fake.last_messages) == 4  # sistema + pregunta y respuesta anteriores + nueva


@pytest.mark.parametrize("header", ["", "Bearer ", "Bearer " + "a" * 32 + "." + "b" * 32])
def test_chat_requires_a_valid_session(chat_client, header):
    chat_client.headers["Authorization"] = header
    response = chat_client.post("/api/web/chat", json={"message": "hola"})
    assert response.status_code == 401


def test_chat_rejects_empty_or_huge_messages(chat_client):
    assert chat_client.post("/api/web/chat", json={"message": ""}).status_code == 422
    assert chat_client.post("/api/web/chat", json={"message": "x" * 2001}).status_code == 422


def test_vendor_libraries_are_local_with_licenses():
    vendor = STATIC / "vendor"
    assert "marked v18" in (vendor / "marked.umd.js").read_text(encoding="utf-8")[:200]
    assert "DOMPurify 3" in (vendor / "purify.min.js").read_text(encoding="utf-8")[:200]
    assert (vendor / "LICENSE-marked.txt").exists() and (vendor / "LICENSE-dompurify.txt").exists()
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert html.index("vendor/purify.min.js") < html.index("js/app.js")


# --- Paso 9c: borrar datos, voz y alto contraste ------------------------------------

from app.channels.deps import get_history  # noqa: E402


@pytest.fixture
def forget_client(chat_client, tmp_path):
    store = HistoryStore(tmp_path / "h.db")
    chat_client.app.dependency_overrides[get_history] = lambda: store
    chat_client.store = store
    return chat_client


def test_forget_deletes_the_conversation_of_this_session_only(forget_client):
    forget_client.post("/api/web/chat", json={"message": "¿Cesantías?"})
    # Otra sesión distinta, con su propia conversación.
    other = forget_client.post("/api/web/session", json={"access_code": "codigo-prueba"}).json()["session_token"]
    forget_client.post("/api/web/chat", json={"message": "¿Qué tasa tiene el crédito de vivienda?"}, headers={"Authorization": f"Bearer {other}"})
    assert len(forget_client.fake.last_messages) == 2  # La otra sesión no ve la primera conversación.

    assert forget_client.post("/api/web/forget").json() == {"deleted": True}
    assert forget_client.post("/api/web/forget").json() == {"deleted": False}  # Ya no queda nada.
    # La conversación de la otra sesión sigue intacta.
    forget_client.post("/api/web/chat", json={"message": "¿Y el plazo?"}, headers={"Authorization": f"Bearer {other}"})
    assert len(forget_client.fake.last_messages) == 4


def test_after_forget_the_bot_starts_from_zero(forget_client):
    forget_client.post("/api/web/chat", json={"message": "¿Cesantías?"})
    forget_client.post("/api/web/forget")
    forget_client.post("/api/web/chat", json={"message": "¿Y cuánto tarda?"})
    assert len(forget_client.fake.last_messages) == 2  # Sin historial anterior.


def test_forget_requires_a_session(forget_client):
    forget_client.headers["Authorization"] = ""
    assert forget_client.post("/api/web/forget").status_code == 401


def test_forget_confirmation_text_is_exact():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert "Se borrará tu conversación. Solo se conservan estadísticas anónimas de uso." in html
    assert "<dialog" in html and "Salir y borrar mis datos" in html


def test_voice_and_contrast_controls():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    js = (STATIC / "js" / "app.js").read_text(encoding="utf-8")
    css = (STATIC / "css" / "preb-ia.css").read_text(encoding="utf-8")
    # El micrófono empieza oculto y solo aparece si el navegador lo permite.
    assert re.search(r'id="btn-mic"[^>]*hidden', html)
    assert 'recognition.lang = "es-CO"' in js and 'utterance.lang = "es-CO"' in js
    assert "window.isSecureContext" in js
    assert 'id="btn-contrast" aria-pressed="false"' in html
    assert "html.hc" in css


# --- Política de privacidad ------------------------------------------------------------

def test_privacy_policy_matches_how_the_system_works():
    from app.config import Settings

    html = (STATIC / "privacidad.html").read_text(encoding="utf-8")
    for text in ("Ley 1581 de 2012", "prototipo académico", "EstudIA", "Superintendencia de Industria y Comercio",
                 "[cédula oculta]", "[teléfono oculto]", "Salir y borrar mis datos", "OpenRouter"):
        assert text in html, text
    # Si cambia HISTORY_MAX_TURNS, la política debe actualizarse.
    default_turns = Settings.model_fields["history_max_turns"].default
    assert f"últimos {default_turns} mensajes" in html
    assert 'href="css/preb-ia.css"' in html  # Sin CDN.


def test_privacy_policy_has_placeholders_for_real_contact_data():
    """Recordatorio: los marcadores se reemplazan con datos reales antes de publicar."""
    html = (STATIC / "privacidad.html").read_text(encoding="utf-8")
    assert "@prebel.com.co" not in html  # No se inventa un contacto de Prebel.


def test_app_icon_for_meta():
    import struct

    data = (Path(__file__).parent.parent / "docs" / "preb-ia-icono-1024.png").read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    assert struct.unpack(">II", data[16:24]) == (1024, 1024)


def test_forget_returns_503_when_history_is_down(forget_client, monkeypatch):
    from app.brain.messages import DELETE_FAILED
    from app.storage.history import HistoryUnavailable

    def fail(user_key):
        raise HistoryUnavailable("caído")

    monkeypatch.setattr(forget_client.store, "delete_user", fail)
    response = forget_client.post("/api/web/forget")
    assert response.status_code == 503 and response.json()["detail"] == DELETE_FAILED


# --- Portada: WhatsApp visible pero inactivo ---------------------------------------------

def _whatsapp_button(html: str) -> str:
    match = re.search(r'<button[^>]*id="btn-whatsapp"[^>]*>', html, re.DOTALL)
    assert match, "no se encontró el botón de WhatsApp"
    return match.group(0)


def test_whatsapp_button_is_always_visible_but_inactive():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    button = _whatsapp_button(html)
    assert 'aria-disabled="true"' in button
    assert "hidden" not in button  # Se ve siempre, aunque WHATSAPP_PUBLIC_NUMBER esté vacío.
    assert "href" not in button and "wa.me" not in html  # No abre ningún enlace.
    assert 'type="button"' in button  # No envía formularios.
    assert 'title="El canal de WhatsApp está construido; se activará cuando Meta verifique la cuenta de la empresa."' in button
    assert "Próximamente · en verificación con Meta" in html
    assert 'aria-describedby="whatsapp-soon whatsapp-soon-detail"' in button


def test_whatsapp_button_never_gets_a_link_from_javascript():
    js = (STATIC / "js" / "app.js").read_text(encoding="utf-8")
    assert "btn-whatsapp" not in js and "wa.me" not in js  # El JS no le pone enlace al botón.
    assert "o por WhatsApp" not in js  # El paso 1 no invita a un canal inactivo.


def test_whatsapp_button_styles():
    css = (STATIC / "css" / "preb-ia.css").read_text(encoding="utf-8")
    rule = re.search(r"\.btn--soon \{[^}]*\}", css).group(0)
    assert "cursor: not-allowed" in rule and "opacity: 0.55" in rule
    assert "html.hc .btn--soon" in css  # Alto contraste.
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert 'class="btn btn--primary btn--main" id="btn-start-web"' in html  # Chat web: opción principal.


# --- Código de acceso opcional y límite de mensajes -----------------------------------------

def test_without_code_the_whole_flow_works_without_asking(chat_client):
    chat_client.app.dependency_overrides[get_settings] = lambda: make_settings(web_access_code="")
    assert chat_client.get("/api/web/config").json()["access_code_required"] is False
    token = chat_client.post("/api/web/session", json={}).json()["session_token"]
    response = chat_client.post("/api/web/chat", json={"message": "hola"},
                                headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200


def test_with_code_the_flow_still_asks_for_it(chat_client):
    assert chat_client.get("/api/web/config").json()["access_code_required"] is True
    assert chat_client.post("/api/web/session", json={"access_code": "otro"}).status_code == 401
    assert chat_client.post("/api/web/session", json={"access_code": "codigo-prueba"}).status_code == 200


def test_message_limit_per_session(chat_client):
    from app.brain.messages import WEB_RATE_LIMITED

    chat_client.app.dependency_overrides[get_settings] = lambda: make_settings(web_max_messages_per_hour=3)
    for _ in range(3):
        assert chat_client.post("/api/web/chat", json={"message": "hola"}).status_code == 200
    blocked = chat_client.post("/api/web/chat", json={"message": "hola"})
    assert blocked.status_code == 429 and blocked.json()["detail"] == WEB_RATE_LIMITED
    # Otra sesión de la misma IP sí puede seguir (hasta el límite por IP).
    other = chat_client.post("/api/web/session", json={"access_code": "codigo-prueba"}).json()["session_token"]
    response = chat_client.post("/api/web/chat", json={"message": "hola"}, headers={"Authorization": f"Bearer {other}"})
    assert response.status_code == 200


def test_new_sessions_do_not_bypass_the_ip_limit(chat_client):
    chat_client.app.dependency_overrides[get_settings] = lambda: make_settings(
        web_max_messages_per_hour=1, web_access_code="")
    statuses = []
    for _ in range(web.IP_MULTIPLIER + 1):
        token = chat_client.post("/api/web/session", json={}).json()["session_token"]
        statuses.append(chat_client.post("/api/web/chat", json={"message": "hola"},
                                         headers={"Authorization": f"Bearer {token}"}).status_code)
    assert statuses == [200] * web.IP_MULTIPLIER + [429]


def test_zero_disables_the_message_limit(chat_client):
    chat_client.app.dependency_overrides[get_settings] = lambda: make_settings(web_max_messages_per_hour=0)
    assert all(chat_client.post("/api/web/chat", json={"message": "hola"}).status_code == 200 for _ in range(5))


def test_startup_warning_only_without_code(caplog):
    import logging

    with caplog.at_level(logging.WARNING):
        assert web.warn_if_no_access_code(make_settings(web_access_code="")) is True
        assert web.warn_if_no_access_code(make_settings()) is False
    assert caplog.text.count("Chat web SIN código de acceso: úsalo solo para demostraciones.") == 1


def test_env_example_explains_both_options():
    env = (Path(__file__).parent.parent / ".env.example").read_text(encoding="utf-8")
    assert "Con valor" in env and "Vacío (WEB_ACCESS_CODE=)" in env
    assert re.search(r"(?m)^WEB_MAX_MESSAGES_PER_HOUR=30$", env)


def test_page_shows_rate_limit_message():
    js = (STATIC / "js" / "app.js").read_text(encoding="utf-8")
    assert "response.status === 429" in js
