"""Foto + texto + muestra de voz -> vídeo de un avatar que dice el texto con esa voz."""

from typing import Literal

from pydantic import BaseModel, Field, model_validator

from ...base import Archivo, Cadena, ErrorCadena, Paso
from ...modelos import coste_avatar_turbo, coste_voz_turbo, duracion_estimada

URL = r"^https?://\S+$"

Idioma = Literal[
    "ar", "be", "bg", "ca", "cs", "da", "de", "el", "en", "es", "fa", "fi", "fr", "he",
    "hi", "hr", "hu", "id", "it", "ja", "ko", "mk", "ms", "nl", "pl", "pt", "ro", "ru",
    "sk", "sl", "sr", "sv", "ta", "th", "tl", "tr", "uk", "vi", "zh",
]  # fmt: skip
Voz = Literal[
    "Jonah", "Nadine", "Tabitha", "Soren", "Elowen", "Vincent", "Jocelyn", "Marielle",
    "Corinne", "Lucian", "Kieran", "Hugh", "Noelle", "Bram", "Ewan", "Iona", "Cecily",
    "Simon", "Weston", "Felicity", "Gareth", "Rory", "Meredith", "Sabrina",
]  # fmt: skip


class Entrada(BaseModel):
    image_url: str | None = Field(
        None,
        pattern=URL,
        description="Foto de la persona, con la cara visible. El vídeo sale con la forma de "
        "la foto. Obligatoria, salvo con stop_after=voice.",
        json_schema_extra={"ui": "imagen"},
    )
    text: str | None = Field(
        None,
        min_length=1,
        max_length=1000,
        description="Lo que dirá el avatar. Obligatorio, salvo si envías speech_audio_url.",
        json_schema_extra={"ui": "texto"},
    )
    reference_audio_url: str | None = Field(
        None,
        pattern=URL,
        description="Muestra de la voz que se clona, con una sola persona hablando. "
        "Solo se usan los 3 primeros minutos. "
        "Sin muestra se usa la voz de catálogo de voice.",
        json_schema_extra={"ui": "audio"},
    )
    language: Idioma = Field("es", description="Idioma del texto.")
    stop_after: Literal["voice", "video"] = Field(
        "video",
        description="Con voice, la cadena para tras generar el audio: sirve para escucharlo "
        "por céntimos antes de pagar el vídeo.",
    )
    resolution: Literal["1080p", "2k"] = Field(
        "1080p", description="Resolución del vídeo. En 2k cuesta un 75 % más."
    )
    voice: Voz = Field(
        "Jonah",
        description="Voz de catálogo de HeyGen. Se ignora si hay muestra de voz.",
        json_schema_extra={"avanzado": True},
    )
    speech_audio_url: str | None = Field(
        None,
        pattern=URL,
        description="Audio ya generado. Si lo envías, la cadena se salta la voz y va directa "
        "al vídeo; text solo se usa para estimar el coste.",
        json_schema_extra={"ui": "audio", "avanzado": True},
    )
    motion_prompt: str | None = Field(
        None,
        max_length=1200,
        description="Indicaciones de gestos y expresión, por ejemplo: natural hand gestures, "
        "friendly expression.",
        json_schema_extra={"ui": "texto", "avanzado": True},
    )
    motion_expressiveness: Literal["default", "less"] = Field(
        "default",
        description="Con less, los gestos son menos y más pequeños. Si choca con motion_prompt, "
        "manda motion_prompt.",
        json_schema_extra={"avanzado": True},
    )
    expressiveness_boost: float = Field(
        1.0,
        ge=0,
        le=1,
        description="Expresividad de la voz, de 0 a 1.",
        json_schema_extra={"avanzado": True},
    )
    max_cost_usd: float = Field(
        1.5,
        gt=0,
        le=20,
        description="Tope de gasto estimado. Se comprueba al empezar y otra vez con la "
        "duración real del audio, antes del vídeo. No protege si envías speech_audio_url "
        "sin text, porque no se conoce la duración.",
        json_schema_extra={"avanzado": True},
    )

    @model_validator(mode="after")
    def _combinaciones(self):
        if not self.text and not self.speech_audio_url:
            raise ValueError("Falta text: escribe lo que dirá el avatar.")
        if self.stop_after == "voice" and self.speech_audio_url:
            raise ValueError("Con speech_audio_url no hay voz que generar: usa stop_after=video.")
        if self.stop_after == "video" and not self.image_url:
            raise ValueError("Falta image_url: añade la foto del avatar.")
        return self


class Salida(BaseModel):
    video: Archivo | None = Field(None, description="Vídeo final. Vacío con stop_after=voice.")
    audio: Archivo = Field(description="Audio que dice el avatar.")
    duration: float | None = Field(None, description="Duración del audio en segundos, si se conoce.")
    estimated_cost_usd: float | None = Field(
        None, description="Coste estimado con la duración real. El cobro exacto está en fal.ai."
    )


class AvatarVoz(Cadena):
    id = "tomas233/avatar-voz"
    titulo = "Avatar con tu voz"
    descripcion = (
        "Una foto, un texto y una muestra de voz se convierten en un vídeo en el que "
        "el avatar dice el texto con esa voz."
    )
    precio = (
        "Unos 0,05 USD por segundo de vídeo a 1080p, en segundos enteros, más menos de un céntimo de voz. "
        "Un clip de 8 s cuesta unos 0,40 USD."
    )
    pasos = [
        Paso("voz", "Clonar la voz y decir el texto", "heygen/heygen-voice/turbo"),
        Paso("video", "Animar la foto con ese audio", "heygen/avatar-6/turbo/image-to-video"),
    ]
    Entrada = Entrada
    Salida = Salida

    def estimar(self, entrada: Entrada) -> float | None:
        if entrada.speech_audio_url and not entrada.text:
            return None
        coste = 0.0 if entrada.speech_audio_url else coste_voz_turbo(entrada.text)
        if entrada.stop_after == "video":
            coste += coste_avatar_turbo(duracion_estimada(entrada.text), entrada.resolution)
        return round(coste, 4)

    def ejecutar(self, entrada: Entrada, ctx) -> Salida:
        self._comprobar_tope(self.estimar(entrada), entrada)
        duracion, coste = None, 0.0

        if entrada.speech_audio_url:
            ctx.saltar("voz")
            audio = Archivo(url=entrada.speech_audio_url)
            coste = None
        else:
            args = {
                "text": entrada.text,
                "language": entrada.language,
                "expressiveness_boost": entrada.expressiveness_boost,
            }
            if entrada.reference_audio_url:
                args["reference_audio_url"] = entrada.reference_audio_url
            else:
                args["voice"] = entrada.voice
            voz = ctx.llamar("voz", args)
            audio, duracion = Archivo(**voz["audio"]), voz.get("duration")
            coste = coste_voz_turbo(entrada.text)
            ctx.parcial(audio=audio.model_dump(), duration=duracion)

        if entrada.stop_after == "voice":
            ctx.saltar("video")
            return Salida(audio=audio, duration=duracion, estimated_cost_usd=round(coste, 4))

        if duracion is not None:
            coste += coste_avatar_turbo(duracion, entrada.resolution)
            self._comprobar_tope(coste, entrada)
        args = {
            "image_url": entrada.image_url,
            "audio_url": audio.url,
            "resolution": entrada.resolution,
            "motion_expressiveness": entrada.motion_expressiveness,
        }
        if entrada.motion_prompt:
            args["motion_prompt"] = entrada.motion_prompt
        video = ctx.llamar("video", args)

        return Salida(
            video=Archivo(**video["video"]),
            audio=audio,
            duration=duracion,
            estimated_cost_usd=None if coste is None else round(coste, 4),
        )

    @staticmethod
    def _comprobar_tope(coste: float | None, entrada: Entrada):
        if coste is not None and coste > entrada.max_cost_usd:
            raise ErrorCadena(
                f"El coste estimado ({coste:.2f} USD) supera el tope de "
                f"{entrada.max_cost_usd:.2f} USD. Acorta el texto o sube max_cost_usd."
            )
