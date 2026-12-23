"""Foto + texto + muestra de voz -> vídeo de un avatar que dice el texto con esa voz."""

from typing import Literal

from pydantic import BaseModel, Field, model_validator

from ... import heygen as hg
from ...base import Archivo, Cadena, Continuacion, Paso
from ...modelos import coste_voz_turbo, duracion_estimada


class Entrada(BaseModel):
    image_url: hg.Imagen = None
    text: str | None = Field(
        None,
        min_length=1,
        max_length=1000,
        description="Lo que dirá el avatar. Obligatorio, salvo si envías speech_audio_url.",
        json_schema_extra={"ui": "texto"} | hg.CAMBIA_VOZ,
    )
    reference_audio_url: hg.Muestra = None
    language: hg.Idioma = "es"
    stop_after: Literal["voice", "video"] = Field(
        "video",
        description="Con voice, la cadena para tras generar el audio: sirve para escucharlo "
        "por céntimos antes de pagar el vídeo.",
    )
    resolution: hg.Resolucion = "1080p"
    voice: hg.Voz = "Jonah"
    speech_audio_url: str | None = Field(
        None,
        pattern=hg.URL,
        description="Audio ya generado. Si lo envías, la cadena se salta la voz y va directa "
        "al vídeo; text solo se usa para estimar el coste.",
        json_schema_extra={"ui": "audio"} | hg.AVANZADO,
    )
    motion_prompt: hg.Gestos = None
    motion_expressiveness: hg.CantidadGestos = "default"
    expressiveness_boost: hg.Expresividad = 1.0
    max_cost_usd: hg.Tope = 1.5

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
        "Unos 0,05 USD por segundo de vídeo a 1080p, en segundos enteros, más menos de un "
        "céntimo de voz. Un clip de 8 s cuesta unos 0,40 USD."
    )
    pasos = [
        Paso("voz", "Clonar la voz y decir el texto", hg.VOZ),
        Paso("video", "Animar la foto con ese audio", hg.AVATAR),
    ]
    continuaciones = [
        Continuacion(
            "Usar esta voz para el vídeo",
            tiene="audio",
            falta="video",
            copiar={"speech_audio_url": "salida.audio.url", "text": "entrada.text"},
            fijar={"stop_after": "video"},
        )
    ]
    Entrada = Entrada
    Salida = Salida

    def estimar(self, entrada: Entrada) -> float | None:
        if entrada.speech_audio_url and not entrada.text:
            return None
        coste = 0.0 if entrada.speech_audio_url else coste_voz_turbo(entrada.text)
        if entrada.stop_after == "video":
            coste += hg.coste_video(duracion_estimada(entrada.text), entrada)
        return round(coste, 4)

    def ejecutar(self, entrada: Entrada, ctx) -> Salida:
        hg.comprobar_tope(self.estimar(entrada), entrada.max_cost_usd)
        if entrada.speech_audio_url:
            ctx.saltar("voz")
            audio = Archivo(url=entrada.speech_audio_url)
            return Salida(audio=audio, video=hg.animar(ctx, "video", audio, entrada))

        audio, duracion, coste = hg.decir(ctx, "voz", entrada.text, entrada)
        video = None
        if entrada.stop_after == "voice":
            ctx.saltar("video")
        else:
            coste += hg.coste_video(duracion, entrada)
            hg.comprobar_tope(coste, entrada.max_cost_usd)
            video = hg.animar(ctx, "video", audio, entrada)
        return Salida(
            video=video, audio=audio, duration=duracion, estimated_cost_usd=round(coste, 4)
        )
