import asyncio
import logging
import threading
import time

import ctranslate2
import numpy as np
from faster_whisper import WhisperModel

from app.core.config import settings

logger = logging.getLogger("uvicorn.error")

_model: WhisperModel | None = None
_load_lock = threading.Lock()
_semaphore: asyncio.Semaphore | None = None


def _check_device() -> None:
    """Con REQUIRE_GPU el servicio no arranca si Whisper no va a quedar en la GPU."""
    if settings.asr_device == "cuda":
        if ctranslate2.get_cuda_device_count() < 1:
            raise RuntimeError(
                "ASR_DEVICE=cuda pero el contenedor no ve ninguna GPU "
                "(falta 'deploy.resources' en docker-compose o la imagen no se construyo con GPU=1)."
            )
    elif settings.require_gpu:
        raise RuntimeError(f"REQUIRE_GPU=true pero ASR_DEVICE={settings.asr_device}: debe ser cuda.")


def load_model() -> WhisperModel:
    """Carga el modelo una sola vez. Se llama desde el lifespan de FastAPI.

    El modelo vive en una variable global del proceso: una vez en la GPU se queda
    ahi (CTranslate2 no lo descarga por inactividad) hasta que el proceso termina.
    """
    global _model

    if _model is not None:
        return _model

    with _load_lock:
        if _model is None:
            _check_device()
            t0 = time.time()
            logger.info(
                "ASR: cargando modelo=%s device=%s compute=%s",
                settings.asr_model_size,
                settings.asr_device,
                settings.asr_compute_type,
            )
            model = WhisperModel(
                settings.asr_model_size,
                device=settings.asr_device,
                compute_type=settings.asr_compute_type,
                cpu_threads=settings.asr_cpu_threads,
            )
            # Calentamiento: reserva la memoria de la GPU y compila los kernels al
            # arrancar, no en la primera verificacion de un usuario.
            segments, _ = model.transcribe(np.zeros(16000, dtype=np.float32), language=settings.asr_language)
            list(segments)
            _model = model
            logger.info("ASR: modelo listo en %.2fs (%s)", time.time() - t0, settings.asr_device)

    return _model


def get_model() -> WhisperModel:
    if _model is None:
        return load_model()
    return _model


def get_semaphore() -> asyncio.Semaphore:
    """Limita transcripciones concurrentes: CTranslate2 ya usa varios hilos,
    y dos transcripciones a la vez en pocos cores se estorban entre si."""
    global _semaphore
    if _semaphore is None:
        _semaphore = asyncio.Semaphore(settings.asr_max_concurrency)
    return _semaphore
