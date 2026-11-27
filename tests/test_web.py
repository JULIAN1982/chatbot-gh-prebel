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
    for text in ("Hola, soy Preb-IA", "Así funciona", "Chatear aquí", "Por WhatsApp", 'lang="es-CO"'):
        assert text in html
    assert html.count("<legend>") == 2 and 'role="alert"' in html
    assert ".innerHTML" not in (STATIC / "js" / "app.js").read_text(encoding="utf-8")
