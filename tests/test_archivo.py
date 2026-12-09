"""Archivo de revision: la INE y el video de cada intento, para verlos en el panel."""
import os
import time

import httpx
import pytest

from app.core import acceso
from app.core.config import settings
from app.core.rate_limit import login_global_limiter, login_ip_limiter
from app.main import app
from app.services import archivo

SESION = "ses_" + "a1" * 16
JPEG = b"\xff\xd8\xff\xe0" + b"0" * 64
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64
CORREO = "admin@ejemplo.com"
CLAVE = "una-clave-de-prueba"


@pytest.fixture
def carpeta(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "archivo_dir", str(tmp_path))
    monkeypatch.setattr(settings, "archivo_dias", 30)
    return tmp_path


def _video(tmp_path, nombre="subida.webm", contenido=b"video-de-prueba"):
    origen = tmp_path / nombre
    origen.write_bytes(contenido)
    return str(origen)


def test_apagado_no_guarda_nada(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "archivo_dir", "")
    assert not archivo.activo()
    archivo.guardar_ine(SESION, JPEG)
    archivo.guardar_video(SESION, 1, _video(tmp_path))
    assert archivo.listar(SESION) == []
    assert archivo.ruta(SESION, "ine.jpg") is None
    assert archivo.limpiar() == 0
    assert os.listdir(tmp_path) == ["subida.webm"]


def test_guarda_ine_y_videos(carpeta, tmp_path_factory):
    otro = tmp_path_factory.mktemp("subidas")
    archivo.guardar_ine(SESION, JPEG)
    archivo.guardar_video(SESION, 1, _video(otro, "a.webm", b"uno"))
    archivo.guardar_video(SESION, 2, _video(otro, "b.MP4", b"dos-dos"))

    assert archivo.listar(SESION) == [
        {"nombre": "ine.jpg", "tipo": "image/jpeg", "bytes": len(JPEG)},
        {"nombre": "intento-1.webm", "tipo": "video/webm", "bytes": 3},
        {"nombre": "intento-2.mp4", "tipo": "video/mp4", "bytes": 7},
    ]
    ruta, tipo = archivo.ruta(SESION, "intento-2.mp4")
    assert tipo == "video/mp4" and open(ruta, "rb").read() == b"dos-dos"
    # No quedan temporales a medias.
    assert not [n for n in os.listdir(carpeta / SESION) if n.endswith(".tmp")]


def test_guarda_la_cara_de_la_ine(carpeta, tmp_path_factory):
    archivo.guardar_video(SESION, 1, _video(tmp_path_factory.mktemp("s")))
    archivo.guardar_cara(SESION, JPEG)
    archivo.guardar_ine(SESION, PNG)
    archivo.guardar_cara("ses_" + "d4" * 16, None)  # sin cara no escribe nada
    assert [a["nombre"] for a in archivo.listar(SESION)] == ["ine.png", "cara-ine.jpg", "intento-1.webm"]
    assert archivo.ruta(SESION, "cara-ine.jpg")[1] == "image/jpeg"
    assert archivo.listar("ses_" + "d4" * 16) == []


def test_extension_de_la_ine_por_contenido(carpeta):
    archivo.guardar_ine(SESION, PNG)
    assert [a["nombre"] for a in archivo.listar(SESION)] == ["ine.png"]


@pytest.mark.parametrize("sesion, nombre", [
    ("../otra", "ine.jpg"),
    ("ses_corta", "ine.jpg"),
    (SESION, "../ine.jpg"),
    (SESION, "..\\ine.jpg"),
    (SESION, "intento-1.exe"),
    (SESION, "secreto.txt"),
    (SESION, ""),
])
def test_no_sale_de_la_carpeta(carpeta, sesion, nombre):
    archivo.guardar_ine(SESION, JPEG)
    (carpeta / SESION / "secreto.txt").write_text("x")
    assert archivo.ruta(sesion, nombre) is None
    # Y lo que no es del archivo tampoco se lista.
    assert [a["nombre"] for a in archivo.listar(SESION)] == ["ine.jpg"]


def test_sesion_invalida_no_escribe(carpeta):
    archivo.guardar_ine("../fuera", JPEG)
    archivo.guardar_ine("ses_x", JPEG)
    assert os.listdir(carpeta) == []


def test_carpeta_no_disponible_no_truena(tmp_path, monkeypatch):
    # Un archivo donde deberia ir la carpeta: no se puede crear nada adentro.
    estorbo = tmp_path / "ocupado"
    estorbo.write_text("x")
    monkeypatch.setattr(settings, "archivo_dir", str(estorbo))
    archivo.guardar_ine(SESION, JPEG)
    archivo.guardar_video(SESION, 1, _video(tmp_path))
    assert archivo.listar(SESION) == []
    assert archivo.limpiar() == 0


def test_limpia_lo_que_pasa_de_los_dias(carpeta):
    vieja, nueva = "ses_" + "b2" * 16, "ses_" + "c3" * 16
    archivo.guardar_ine(vieja, JPEG)
    archivo.guardar_ine(nueva, JPEG)
    (carpeta / "no-es-sesion").mkdir()
    hace_31_dias = time.time() - 31 * 86400
    os.utime(carpeta / vieja / "ine.jpg", (hace_31_dias, hace_31_dias))

    assert archivo.limpiar() == 1
    assert sorted(os.listdir(carpeta)) == sorted(["no-es-sesion", nueva])


# ---------------------------------------------------------------- panel

@pytest.fixture
def cuenta(monkeypatch):
    monkeypatch.setattr(settings, "admin_email", CORREO)
    monkeypatch.setattr(settings, "admin_password_hash", acceso.hash_password(CLAVE))
    login_ip_limiter._hits.clear()
    login_global_limiter._hits.clear()


def _cliente() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def test_el_panel_sirve_los_archivos_solo_al_admin(carpeta, cuenta):
    archivo.guardar_ine(SESION, JPEG)
    url = f"/panel/sesion/{SESION}/archivo/ine.jpg"
    async with _cliente() as c:
        assert (await c.get(url)).status_code == 401
        await c.post("/login", data={"email": CORREO, "password": CLAVE})
        r = await c.get(url)
        assert r.status_code == 200 and r.content == JPEG
        assert r.headers["content-type"] == "image/jpeg"
        assert r.headers["cache-control"] == "no-store"
        assert (await c.get(f"/panel/sesion/{SESION}/archivo/intento-1.webm")).status_code == 404
        assert (await c.get(f"/panel/sesion/{SESION}/archivo/secreto.txt")).status_code == 404
