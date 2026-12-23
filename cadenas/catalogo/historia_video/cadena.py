"""Historia + foto + muestra de voz -> guion, título, post, voz y vídeo."""

import json
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, model_validator

from ... import heygen as hg
from ...base import Archivo, Cadena, Cancelada, Continuacion, ErrorCadena, Paso, SinAcceso
from ...modelos import coste_voz_turbo, duracion_estimada

# El segundo solo se usa si el primero falla: a veces se satura o lo retiran.
MODELOS_GUION = ["google/gemini-3.6-flash", "google/gemini-3.8-flash"]
COSTE_GUION = 0.01  # aproximado: se cobra por tokens
PALABRAS_POR_SEGUNDO = 2.5
MARGEN = 2  # segundos que se toleran por encima de la duración pedida

ESTILOS = {
    "tip": "un consejo práctico y cercano para redes sociales, que enganche en la primera frase. "
    "Estructura: el problema, el truco y lo que se gana. Título corto y concreto",
    "achievement": "un logro contado a una comunidad de aprendizaje. Estructura: qué usaba y qué "
    "le molestaba, qué ha encontrado y qué gana. Título corto, del estilo «Adiós [herramienta]»",
}


class Entrada(BaseModel):
    image_url: hg.Imagen = None
    story: str | None = Field(
        None,
        min_length=20,
        max_length=5000,
        description="Lo que quieres contar, con tus palabras y sin pulir. Obligatoria, salvo si "
        "envías script o speech_audio_url.",
        json_schema_extra={"ui": "texto", "invalida": ["script", "speech_audio_url"]},
    )
    reference_audio_url: hg.Muestra = None
    duration_seconds: int = Field(
        8,
        ge=5,
        le=60,
        description="Duración aproximada del vídeo. Si la voz se pasa más de 2 segundos, la "
        "cadena pide una vez un guion más corto antes de pagar el vídeo.",
        json_schema_extra={"invalida": ["script", "speech_audio_url"]},
    )
    style: Literal["tip", "achievement"] = Field(
        "tip",
        description="Enfoque del guion: tip es un consejo práctico; achievement, un logro "
        "compartido con una comunidad.",
        json_schema_extra={"invalida": ["script", "speech_audio_url"]},
    )
    language: hg.Idioma = "es"
    stop_after: Literal["script", "voice", "video"] = Field(
        "video",
        description="Hasta dónde llega la cadena. Con script o voice revisas el guion o la voz "
        "por céntimos antes de pagar el vídeo.",
    )
    script: str | None = Field(
        None,
        min_length=1,
        max_length=1500,
        description="Guion ya aprobado. Si lo envías, se dice tal cual y story no se usa.",
        json_schema_extra={"ui": "texto"} | hg.CAMBIA_VOZ,
    )
    resolution: hg.Resolucion = "1080p"
    voice: hg.Voz = "Jonah"
    speech_audio_url: str | None = Field(
        None,
        pattern=hg.URL,
        description="Audio ya generado. Si lo envías, la cadena va directa al vídeo; script "
        "solo se usa para estimar el coste.",
        json_schema_extra={"ui": "audio"} | hg.AVANZADO,
    )
    motion_prompt: hg.Gestos = None
    motion_expressiveness: hg.CantidadGestos = "default"
    expressiveness_boost: hg.Expresividad = 1.0
    max_cost_usd: hg.Tope = 1.5

    @model_validator(mode="after")
    def _combinaciones(self):
        if not (self.story or self.script or self.speech_audio_url):
            raise ValueError("Falta story: cuenta la historia del vídeo.")
        if self.stop_after == "script" and (self.script or self.speech_audio_url):
            raise ValueError("Ya envías el guion o la voz: usa stop_after=voice o video.")
        if self.stop_after == "voice" and self.speech_audio_url:
            raise ValueError("Con speech_audio_url no hay voz que generar: usa stop_after=video.")
        if self.stop_after == "video" and not self.image_url:
            raise ValueError("Falta image_url: añade la foto del avatar.")
        return self


class Salida(BaseModel):
    script: str | None = Field(None, description="Guion que dice el avatar.")
    title: str | None = Field(None, description="Título. Solo si la cadena escribe el guion.")
    post: str | None = Field(
        None, description="Borrador del post que acompaña al vídeo. Solo si escribe el guion."
    )
    audio: Archivo | None = Field(None, description="Voz. Vacía con stop_after=script.")
    video: Archivo | None = Field(None, description="Vídeo final, si la cadena llega hasta él.")
    duration: float | None = Field(None, description="Duración del audio en segundos, si se conoce.")
    estimated_cost_usd: float | None = Field(
        None, description="Coste estimado. El cobro exacto está en fal.ai."
    )


class Guion(BaseModel):
    script: str = Field(min_length=1, max_length=5000)
    title: str
    post: str


def instrucciones(entrada: Entrada, acortar: str | None = None) -> str:
    palabras = int(entrada.duration_seconds * PALABRAS_POR_SEGUNDO * (0.8 if acortar else 1))
    corto = f"\n\nEste guion ha salido demasiado largo. Acórtalo:\n{acortar}" if acortar else ""
    return (
        "Eres guionista de vídeos cortos en los que una persona habla a cámara. A partir de la "
        f"historia, escribe {ESTILOS[entrada.style]}.\n\n"
        "Reglas:\n"
        f"- Todo en el idioma con código ISO «{entrada.language}», en primera persona.\n"
        f"- El guion tiene como máximo {palabras} palabras.\n"
        "- El guion es solo lo que se dice en voz alta: sin emojis, hashtags ni acotaciones.\n"
        "- No inventes datos, cifras ni resultados que no estén en la historia.\n\n"
        "Devuelve SOLO un JSON con tres claves de texto: script (el guion), title (el título) "
        "y post (borrador del post que acompaña al vídeo, de 3 a 5 frases).\n\n"
        f"Historia:\n{entrada.story}{corto}"
    )


def leer_guion(texto: str) -> Guion:
    """El modelo a veces envuelve el JSON en texto o en un bloque de código."""
    try:
        return Guion.model_validate(json.loads(texto[texto.index("{") : texto.rindex("}") + 1]))
    except (ValueError, ValidationError):
        raise ErrorCadena("El modelo de texto no ha devuelto un guion válido.") from None


def escribir(ctx, entrada: Entrada, acortar: str | None = None) -> tuple[Guion, float]:
    prompt = instrucciones(entrada, acortar)
    for modelo in MODELOS_GUION:
        try:
            # Gemini 3.6 Flash no acepta la petición sin reasoning.
            r = ctx.llamar("guion", {"model": modelo, "prompt": prompt, "reasoning": True})
            if r.get("error"):
                raise ErrorCadena(f"Ha fallado {modelo}: {r['error']}")
            guion = leer_guion(r["output"])
            ctx.parcial(**guion.model_dump())
            return guion, (r.get("usage") or {}).get("cost", COSTE_GUION)
        except (Cancelada, SinAcceso):
            raise
        except ErrorCadena as e:
            if modelo == MODELOS_GUION[-1]:
                raise
            ctx.log(f"{e} Pruebo con el modelo de reserva.")
    raise AssertionError("MODELOS_GUION está vacío")


class HistoriaVideo(Cadena):
    id = "tomas233/historia-video"
    titulo = "De una historia a un vídeo"
    descripcion = (
        "Cuentas algo con tus palabras y la cadena escribe el guion, lo dice con tu voz y anima "
        "tu foto. También devuelve un título y un borrador de post."
    )
    precio = (
        "Alrededor de un céntimo por el guion y la voz, más 0,05 USD por segundo de vídeo a "
        "1080p. Un clip de 8 s cuesta unos 0,41 USD."
    )
    pasos = [
        Paso("guion", "Escribir el guion y el post", "openrouter/router"),
        Paso("voz", "Clonar la voz y decir el guion", hg.VOZ),
        Paso("video", "Animar la foto con ese audio", hg.AVATAR),
    ]
    continuaciones = [
        Continuacion(
            "Usar este guion para la voz",
            tiene="script",
            falta="audio",
            copiar={"script": "salida.script"},
            fijar={"stop_after": "voice"},
        ),
        Continuacion(
            "Usar esta voz para el vídeo",
            tiene="audio",
            falta="video",
            copiar={"script": "salida.script", "speech_audio_url": "salida.audio.url"},
            fijar={"stop_after": "video"},
        ),
    ]
    Entrada = Entrada
    Salida = Salida

    def estimar(self, entrada: Entrada) -> float | None:
        if entrada.speech_audio_url and not entrada.script:
            return None
        escribe = not (entrada.script or entrada.speech_audio_url)
        coste = COSTE_GUION if escribe else 0.0
        if entrada.stop_after == "script":
            return coste
        segundos = duracion_estimada(entrada.script) if entrada.script else entrada.duration_seconds
        if not entrada.speech_audio_url:
            coste += coste_voz_turbo(entrada.script) if entrada.script else 0.001
        if entrada.stop_after == "video":
            coste += hg.coste_video(segundos, entrada)
        return round(coste, 4)

    def ejecutar(self, entrada: Entrada, ctx) -> Salida:
        hg.comprobar_tope(self.estimar(entrada), entrada.max_cost_usd)
        if entrada.speech_audio_url:
            ctx.saltar("guion")
            ctx.saltar("voz")
            audio = Archivo(url=entrada.speech_audio_url)
            video = hg.animar(ctx, "video", audio, entrada)
            return Salida(script=entrada.script, audio=audio, video=video)

        coste = 0.0
        if entrada.script:
            ctx.saltar("guion")
            salida = Salida(script=entrada.script)
            ctx.parcial(script=entrada.script)
        else:
            guion, coste = escribir(ctx, entrada)
            salida = Salida(**guion.model_dump())

        if entrada.stop_after == "script":
            ctx.saltar("voz")
            ctx.saltar("video")
        else:
            audio, duracion, c = hg.decir(ctx, "voz", salida.script, entrada)
            coste += c
            if not entrada.script and duracion > entrada.duration_seconds + MARGEN:
                ctx.log(f"La voz dura {duracion:.1f} s: pido un guion más corto.")
                guion, c = escribir(ctx, entrada, acortar=salida.script)
                salida = Salida(**guion.model_dump())
                coste += c
                audio, duracion, c = hg.decir(ctx, "voz", salida.script, entrada)
                coste += c
            salida.audio, salida.duration = audio, duracion
            if entrada.stop_after == "voice":
                ctx.saltar("video")
            else:
                coste += hg.coste_video(duracion, entrada)
                hg.comprobar_tope(coste, entrada.max_cost_usd)
                salida.video = hg.animar(ctx, "video", audio, entrada)
        salida.estimated_cost_usd = round(coste, 4)
        return salida
