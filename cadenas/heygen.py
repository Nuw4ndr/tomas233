"""Los dos pasos de HeyGen que comparten las cadenas de avatar: decir un texto y animar una foto."""

from typing import Annotated, Any, Literal

from pydantic import Field

from .base import Archivo, Contexto, ErrorCadena
from .modelos import coste_avatar_turbo, coste_voz_turbo

VOZ = "heygen/heygen-voice/turbo"
AVATAR = "heygen/avatar-6/turbo/image-to-video"
URL = r"^https?://\S+$"
AVANZADO = {"avanzado": True}
# En el playground, cambiar uno de estos campos descarta la voz ya generada.
CAMBIA_VOZ = {"invalida": ["speech_audio_url"]}

# --- Campos de entrada comunes. Cada cadena los declara en el orden que le conviene. ---

Imagen = Annotated[
    str | None,
    Field(
        pattern=URL,
        description="Foto de la persona, con la cara visible. El vídeo sale con la forma de "
        "la foto. Obligatoria si la cadena llega hasta el vídeo.",
        json_schema_extra={"ui": "imagen"},
    ),
]
Muestra = Annotated[
    str | None,
    Field(
        pattern=URL,
        description="Muestra de la voz que se clona, con una sola persona hablando. "
        "Solo se usan los 3 primeros minutos. Sin muestra se usa la voz de catálogo de voice.",
        json_schema_extra={"ui": "audio"} | CAMBIA_VOZ,
    ),
]
Idioma = Annotated[
    Literal[
        "ar", "be", "bg", "ca", "cs", "da", "de", "el", "en", "es", "fa", "fi", "fr", "he",
        "hi", "hr", "hu", "id", "it", "ja", "ko", "mk", "ms", "nl", "pl", "pt", "ro", "ru",
        "sk", "sl", "sr", "sv", "ta", "th", "tl", "tr", "uk", "vi", "zh",
    ],
    Field(description="Idioma en el que habla el avatar.", json_schema_extra=CAMBIA_VOZ),
]  # fmt: skip
Resolucion = Annotated[
    Literal["1080p", "2k"],
    Field(description="Resolución del vídeo. En 2k cuesta un 75 % más."),
]
Voz = Annotated[
    Literal[
        "Jonah", "Nadine", "Tabitha", "Soren", "Elowen", "Vincent", "Jocelyn", "Marielle",
        "Corinne", "Lucian", "Kieran", "Hugh", "Noelle", "Bram", "Ewan", "Iona", "Cecily",
        "Simon", "Weston", "Felicity", "Gareth", "Rory", "Meredith", "Sabrina",
    ],
    Field(
        description="Voz de catálogo de HeyGen. Se ignora si hay muestra de voz.",
        json_schema_extra=AVANZADO | CAMBIA_VOZ,
    ),
]  # fmt: skip
Gestos = Annotated[
    str | None,
    Field(
        max_length=1200,
        description="Indicaciones de gestos y expresión, por ejemplo: natural hand gestures, "
        "friendly expression.",
        json_schema_extra={"ui": "texto"} | AVANZADO,
    ),
]
CantidadGestos = Annotated[
    Literal["default", "less"],
    Field(
        description="Con less, los gestos son menos y más pequeños. Si choca con motion_prompt, "
        "manda motion_prompt.",
        json_schema_extra=AVANZADO,
    ),
]
Expresividad = Annotated[
    float,
    Field(
        ge=0,
        le=1,
        description="Expresividad de la voz, de 0 a 1.",
        json_schema_extra=AVANZADO | CAMBIA_VOZ,
    ),
]
Tope = Annotated[
    float,
    Field(
        gt=0,
        le=20,
        description="Tope de gasto estimado, en USD. Se comprueba al empezar y otra vez con la "
        "duración real del audio, antes del vídeo. No protege si envías speech_audio_url "
        "sin su texto, porque no se conoce la duración.",
        json_schema_extra=AVANZADO,
    ),
]


# --- Pasos ---


def decir(ctx: Contexto, paso: str, texto: str, entrada: Any) -> tuple[Archivo, float, float]:
    """Genera la voz. Devuelve el audio, su duración y su coste."""
    args = {
        "text": texto,
        "language": entrada.language,
        "expressiveness_boost": entrada.expressiveness_boost,
    }
    if entrada.reference_audio_url:
        args["reference_audio_url"] = entrada.reference_audio_url
    else:
        args["voice"] = entrada.voice
    r = ctx.llamar(paso, args)
    audio = Archivo(**r["audio"])
    ctx.parcial(audio=audio.model_dump(), duration=r["duration"])
    return audio, r["duration"], coste_voz_turbo(texto)


def animar(ctx: Contexto, paso: str, audio: Archivo, entrada: Any) -> Archivo:
    """Genera el vídeo de la foto diciendo ese audio."""
    args = {
        "image_url": entrada.image_url,
        "audio_url": audio.url,
        "resolution": entrada.resolution,
        "motion_expressiveness": entrada.motion_expressiveness,
    }
    if entrada.motion_prompt:
        args["motion_prompt"] = entrada.motion_prompt
    return Archivo(**ctx.llamar(paso, args)["video"])


def coste_video(segundos: float, entrada: Any) -> float:
    return coste_avatar_turbo(segundos, entrada.resolution)


def comprobar_tope(coste: float | None, tope: float) -> None:
    if coste is not None and coste > tope:
        raise ErrorCadena(
            f"El coste estimado ({coste:.2f} USD) supera el tope de {tope:.2f} USD. "
            "Acorta el texto o sube max_cost_usd."
        )
