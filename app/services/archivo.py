"""Archivo de revision: la INE tal como llego y el video de cada intento.

Sirve para revisar despues, desde el panel, que foto y que video se usaron en
una sesion (por ejemplo, cuando el parecido sale muy bajo). Es distinto de la
evidencia que se entrega al proyecto por webhook (evidencia.py), que es temporal.

Se guarda en ARCHIVO_DIR, una carpeta por sesion:

    <ARCHIVO_DIR>/ses_<id>/ine.jpg          la foto tal como llego
    <ARCHIVO_DIR>/ses_<id>/cara-ine.jpg     la cara que se uso para comparar
    <ARCHIVO_DIR>/ses_<id>/intento-1.webm

En produccion ARCHIVO_DIR es la carpeta compartida del servidor de archivos,
montada en el contenedor. Con ARCHIVO_DIR vacio no se guarda nada. Las carpetas
se borran solas a los ARCHIVO_DIAS dias. Si la carpeta no esta disponible, la
verificacion sigue igual: solo se pierde la copia y queda el aviso en el log.
"""
import logging
import os
import re
import shutil
import time

from app.core.config import settings

logger = logging.getLogger("uvicorn.error")

_SESION = re.compile(r"^ses_[0-9a-f]{32}$")
_NOMBRE = re.compile(r"^(ine\.(jpg|png|webp)|cara-ine\.jpg|intento-[0-9]{1,2}\.(webm|mp4|mov|m4v|avi|mkv))$")
_TIPOS = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp",
          ".webm": "video/webm", ".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime",
          ".mkv": "video/x-matroska", ".avi": "video/x-msvideo"}
_LIMPIEZA_CADA_SEG = 3600
_ultima_limpieza = 0.0


def activo() -> bool:
    return bool(settings.archivo_dir)


def _carpeta(sesion_id: str) -> str | None:
    if not activo() or not _SESION.match(sesion_id or ""):
        return None
    return os.path.join(settings.archivo_dir, sesion_id)


def _extension_imagen(datos: bytes) -> str:
    # Por el contenido real: el servidor ya valido que sea JPEG, PNG o WEBP.
    if datos[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if datos[:4] == b"RIFF" and datos[8:12] == b"WEBP":
        return ".webp"
    return ".jpg"


def _escribir(carpeta: str, nombre: str, escribir) -> None:
    """Escribe a un temporal y lo renombra: nunca queda un archivo a medias."""
    os.makedirs(carpeta, exist_ok=True)
    destino = os.path.join(carpeta, nombre)
    temporal = destino + ".tmp"
    try:
        escribir(temporal)
        os.replace(temporal, destino)
    finally:
        if os.path.exists(temporal):
            os.remove(temporal)


def guardar_ine(sesion_id: str, datos: bytes) -> None:
    """La foto de la INE tal como la mando el proyecto (sin girar ni recortar)."""
    carpeta = _carpeta(sesion_id)
    if carpeta is None or not datos:
        return

    def escribir(ruta: str) -> None:
        with open(ruta, "wb") as f:
            f.write(datos)

    try:
        _escribir(carpeta, "ine" + _extension_imagen(datos), escribir)
    except Exception:
        logger.exception("Archivo: no se pudo guardar la INE de la sesion %s", sesion_id)


def guardar_cara(sesion_id: str, jpeg: bytes | None) -> None:
    """Recorte de la cara de la INE (ya derecha) que se comparo contra el video."""
    carpeta = _carpeta(sesion_id)
    if carpeta is None or not jpeg:
        return

    def escribir(ruta: str) -> None:
        with open(ruta, "wb") as f:
            f.write(jpeg)

    try:
        _escribir(carpeta, "cara-ine.jpg", escribir)
    except Exception:
        logger.exception("Archivo: no se pudo guardar la cara de la INE de la sesion %s", sesion_id)


def guardar_video(sesion_id: str, numero: int, origen: str) -> None:
    """Copia del video de un intento, tal como lo subio el navegador."""
    carpeta = _carpeta(sesion_id)
    if carpeta is None:
        return
    ext = os.path.splitext(origen)[1].lower()
    nombre = f"intento-{int(numero)}{ext}"
    if not _NOMBRE.match(nombre):
        return
    try:
        _escribir(carpeta, nombre, lambda ruta: shutil.copyfile(origen, ruta))
    except Exception:
        logger.exception("Archivo: no se pudo guardar el video del intento %s de la sesion %s", numero, sesion_id)


def listar(sesion_id: str) -> list[dict]:
    """Archivos guardados de la sesion: [{nombre, tipo, bytes}], la INE primero."""
    carpeta = _carpeta(sesion_id)
    if carpeta is None:
        return []
    try:
        nombres = sorted(n for n in os.listdir(carpeta) if _NOMBRE.match(n))
    except OSError:
        return []
    archivos = []
    for nombre in nombres:
        try:
            peso = os.path.getsize(os.path.join(carpeta, nombre))
        except OSError:
            continue
        archivos.append({"nombre": nombre, "tipo": _TIPOS[os.path.splitext(nombre)[1]], "bytes": peso})
    orden = lambda a: (0 if a["nombre"].startswith("ine.") else 1 if a["nombre"].startswith("cara-") else 2, a["nombre"])  # noqa: E731
    return sorted(archivos, key=orden)


def ruta(sesion_id: str, nombre: str) -> tuple[str, str] | None:
    """(ruta en disco, tipo) de un archivo guardado, o None. Solo nombres conocidos:
    asi no se puede pedir nada fuera de la carpeta de la sesion."""
    carpeta = _carpeta(sesion_id)
    if carpeta is None or not _NOMBRE.match(nombre or ""):
        return None
    archivo = os.path.join(carpeta, nombre)
    if not os.path.isfile(archivo):
        return None
    return archivo, _TIPOS[os.path.splitext(nombre)[1]]


def limpiar(ahora: float | None = None) -> int:
    """Borra las carpetas de sesiones con mas de ARCHIVO_DIAS dias. Devuelve cuantas."""
    if not activo():
        return 0
    limite = (ahora or time.time()) - settings.archivo_dias * 86400
    borradas = 0
    try:
        entradas = list(os.scandir(settings.archivo_dir))
    except OSError:
        return 0
    for entrada in entradas:
        try:
            if not entrada.is_dir() or not _SESION.match(entrada.name):
                continue
            # La fecha del archivo mas nuevo: el ultimo intento de la sesion.
            fechas = [f.stat().st_mtime for f in os.scandir(entrada.path)] or [entrada.stat().st_mtime]
            if max(fechas) < limite:
                shutil.rmtree(entrada.path, ignore_errors=True)
                borradas += 1
        except OSError:
            continue
    if borradas:
        logger.info("Archivo: se borraron %d sesiones con mas de %d dias", borradas, settings.archivo_dias)
    return borradas


def limpiar_si_toca() -> None:
    """Para el mantenimiento periodico: limpia como mucho una vez por hora."""
    global _ultima_limpieza
    if not activo() or time.time() - _ultima_limpieza < _LIMPIEZA_CADA_SEG:
        return
    _ultima_limpieza = time.time()
    limpiar()
