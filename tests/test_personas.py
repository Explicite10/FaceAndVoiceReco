"""Regla de "una sola persona": solo cuentan las caras extra que el detector ve con seguridad."""
import numpy as np

from app.core.config import settings
from app.services.face_engine import Face, personas


def _cara(x1, y1, x2, y2, score):
    return Face(bbox=np.array([x1, y1, x2, y2], dtype=np.float32), score=score, row=np.zeros(15, dtype=np.float32))


def test_sin_caras():
    assert personas([]) == 0


def test_una_cara():
    assert personas([_cara(200, 100, 420, 430, 0.93)]) == 1


def test_objeto_del_fondo_con_poca_confianza_no_cuenta():
    # Caso real (sesión de prueba de vida, 11-dic-2026): un adorno con luces del techo salía como
    # "cara" con 0.61-0.69 arriba a la izquierda y rechazaba a una persona que estaba sola.
    principal = _cara(209, 105, 420, 427, 0.938)
    adorno = _cara(2, 0, 191, 163, 0.663)
    assert personas([principal, adorno]) == 1


def test_otra_persona_real_si_cuenta():
    principal = _cara(209, 105, 420, 427, 0.94)
    otra = _cara(450, 120, 560, 250, 0.91)
    assert personas([principal, otra]) == 2


def test_la_principal_es_la_mas_grande_aunque_tenga_menos_confianza():
    grande = _cara(100, 100, 400, 450, 0.70)
    chica = _cara(450, 50, 520, 130, 0.95)
    assert personas([chica, grande]) == 2


def test_umbral_configurable(monkeypatch):
    monkeypatch.setattr(settings, "multi_face_min_score", 0.6)
    principal = _cara(209, 105, 420, 427, 0.938)
    adorno = _cara(2, 0, 191, 163, 0.663)
    assert personas([principal, adorno]) == 2
