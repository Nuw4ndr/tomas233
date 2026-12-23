"""Modelos que usan las cadenas: precio y versión simulada de cada uno.

Los precios son los publicados por fal.ai en diciembre de 2026. Son para estimar:
el gasto real está en https://fal.ai/dashboard.
"""

import io
import json
import math
import wave
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

CARACTERES_POR_SEGUNDO = 16.5  # ritmo medio medido con voces en español

# guardar(nombre, tipo_mime, datos) -> URL
Guardar = Callable[[str, str, bytes], str]


@dataclass(frozen=True)
class Modelo:
    id: str
    nombre: str
    precio: str
    simular: Callable[[dict[str, Any], Guardar, str], dict[str, Any]]


def duracion_estimada(texto: str) -> float:
    return round(max(1.0, len(texto) / CARACTERES_POR_SEGUNDO), 2)


def coste_voz_turbo(texto: str) -> float:
    return len(texto) / 1000 * 0.004


def coste_avatar_turbo(segundos: float, resolucion: str = "1080p") -> float:
    """fal.ai cobra segundos enteros: 7,1 s se pagan como 8."""
    return math.ceil(segundos) * {"1080p": 0.05, "2k": 0.0875}[resolucion]


def _simular_texto(args, guardar, url_video):
    guion = {
        "script": "Este es un guion simulado. Con tu clave de fal.ai, aquí verás tu historia contada en pocas frases.",
        "title": "Título simulado",
        "post": "Este es un post simulado. No sale de tu historia.",
    }
    return {"output": json.dumps(guion, ensure_ascii=False), "usage": {"cost": 0.0}}


def _simular_voz(args, guardar, url_video):
    segundos = duracion_estimada(args["text"])
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\0\0" * int(segundos * 8000))
    datos = buf.getvalue()
    return {
        "audio": {
            "url": guardar("voz-simulada.wav", "audio/wav", datos),
            "content_type": "audio/wav",
            "file_name": "voz-simulada.wav",
            "file_size": len(datos),
        },
        "duration": segundos,
    }


def _simular_avatar(args, guardar, url_video):
    return {
        "video": {
            "url": url_video,
            "content_type": "video/mp4",
            "file_name": "video-simulado.mp4",
        }
    }


MODELOS = {
    m.id: m
    for m in [
        Modelo(
            "openrouter/router",
            "Gemini Flash, vía OpenRouter en fal.ai",
            "por tokens; un guion cuesta alrededor de 0,01 USD",
            _simular_texto,
        ),
        Modelo(
            "heygen/heygen-voice/turbo",
            "HeyGen Voice Turbo",
            "0,004 USD por 1.000 caracteres",
            _simular_voz,
        ),
        Modelo(
            "heygen/avatar-6/turbo/image-to-video",
            "HeyGen Avatar 6 Turbo",
            "0,05 USD por segundo a 1080p y 0,0875 a 2K",
            _simular_avatar,
        ),
    ]
}
