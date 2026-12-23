# tomas233

Cadenas de generación de vídeo con IA. Cada cadena une varios modelos de [fal.ai](https://fal.ai) y, vista desde fuera, se usa como si fuera un solo modelo: tiene su **playground**, su **API** y sus **ejemplos**.

El objetivo es aprender a crear contenido multimedia con IA y compartir lo aprendido con la comunidad de 233 Academy.

## Cadenas

| Cadena | Entrada | Modelos | Coste |
| --- | --- | --- | --- |
| [`tomas233/avatar-voz`](cadenas/catalogo/avatar_voz/cadena.py) | Foto, texto y muestra de voz | HeyGen Voice Turbo → HeyGen Avatar 6 Turbo | Unos 0,40 USD por 8 s |
| [`tomas233/historia-video`](cadenas/catalogo/historia_video/cadena.py) | Historia, foto y muestra de voz | Gemini 3.6 Flash → HeyGen Voice Turbo → HeyGen Avatar 6 Turbo | Unos 0,41 USD por 8 s |

`historia-video` devuelve también el guion, un título y un borrador de post. Con `stop_after` se para en el guion o en la voz para revisarlos. Si Gemini 3.6 Flash falla, prueba con Gemini 3.8 Flash.

## Empezar

Necesitas Python 3.11 o posterior.

```bash
pip install -e .
```

```bash
python -m cadenas
```

Abre <http://localhost:8233>. Sin clave arranca en **modo simulación**: recorre la cadena entera con un vídeo de muestra, sin llamar a fal.ai ni gastar.

Para generar de verdad, copia `.env.example` como `.env`, pon tu `FAL_KEY` y vuelve a arrancar. Con `--simular` se fuerza la simulación aunque haya clave.

## La API

Sigue el modelo de la cola de fal.ai: enviar, consultar y recoger.

| Método | Ruta | Para qué |
| --- | --- | --- |
| `POST` | `/{cadena}` | Enviar la petición |
| `POST` | `/{cadena}/estimate` | Estimar el coste sin gastar |
| `GET` | `/{cadena}/requests/{id}/status` | Estado de la petición y de cada paso |
| `GET` | `/{cadena}/requests/{id}` | Resultado |
| `PUT` | `/{cadena}/requests/{id}/cancel` | Cancelar |

La pestaña API de cada cadena trae los campos y el código en Python, JavaScript y cURL. La especificación OpenAPI está en `/docs` y `/openapi.json`.

## Control del gasto

- El playground enseña el coste estimado y pide confirmación antes de gastar.
- `max_cost_usd` corta la cadena si la estimación lo supera. Se comprueba al empezar y otra vez con la duración real del audio, antes de pagar el vídeo.
- `stop_after: "voice"` genera solo el audio. Si convence, se envía como `speech_audio_url` y la voz no se paga dos veces.
- Si falla un paso, la respuesta conserva en `partial` lo ya generado.
- Una petición no se reenvía si fal.ai tarda en contestar, porque cada envío aceptado se cobra. `fal-client` sí puede reintentar tras un corte de conexión.

Los precios están en `cadenas/modelos.py` y son para estimar. El gasto real está en el panel de fal.ai.

## Privacidad

- El servidor solo escucha en tu equipo, no tiene contraseña y no está pensado para publicarse en internet.
- Las fotos y audios que subes van a fal.ai con un enlace público que caduca en 1 hora. Los resultados siguen la política de conservación de fal.ai.
- Las peticiones se guardan en memoria y se borran al cerrar. Descarga lo que quieras conservar.
- Usa solo tu cara y tu voz, o las de alguien que te haya dado permiso.

## Añadir una cadena

1. Crea `cadenas/catalogo/mi_cadena/` con `cadena.py` y `ejemplos.json`, tomando `avatar_voz` como modelo.
2. Define `Entrada` y `Salida`, la lista de `pasos`, `estimar()` y `ejecutar()`. En `ejecutar()`, llama a cada modelo con `ctx.llamar("paso", argumentos)`.
3. Si genera voz o vídeo con HeyGen, reutiliza los campos y los pasos de `cadenas/heygen.py`. Si usa un modelo nuevo, añádelo a `cadenas/modelos.py` con su precio y su simulación.
4. Añade la cadena a la lista de `cadenas/catalogo/__init__.py`.

Si la cadena puede parar a medias, declara `continuaciones`: son los botones del playground para seguir sin pagar dos veces.

El playground, la API y la documentación salen solos de esas definiciones.

## Pruebas

```bash
pip install -e ".[dev]"
```

```bash
python -m pytest
```

No llaman a fal.ai ni gastan.
