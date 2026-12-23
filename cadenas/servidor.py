"""API HTTP y web. Cada cadena se usa igual que un modelo en la cola de fal.ai."""

import dataclasses
import inspect
import json
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .base import Cadena, ErrorCadena
from .catalogo import CADENAS
from .cola import Cola, Peticion
from .modelos import MODELOS
from .proveedores import Proveedor

WEB = Path(__file__).parent / "web"
MAXIMO_SUBIDA = 30 * 1024 * 1024


def describir_campos(modelo, prefijo="") -> list[dict[str, Any]]:
    """Aplana el JSON Schema de un modelo para pintar formularios y tablas."""
    esquema = modelo if isinstance(modelo, dict) else modelo.model_json_schema()
    definiciones = esquema.get("$defs", {})
    campos = []
    for nombre, prop in esquema.get("properties", {}).items():
        tipo = next((t for t in prop.get("anyOf", []) if t.get("type") != "null"), prop)
        ref = tipo.get("$ref")
        campos.append(
            {
                "nombre": prefijo + nombre,
                "tipo": ref.rsplit("/", 1)[1] if ref else tipo.get("type", "any"),
                "opciones": tipo.get("enum"),
                "maximo": tipo.get("maxLength"),
                "defecto": prop.get("default"),
                "obligatorio": nombre in esquema.get("required", []),
                "descripcion": prop.get("description", ""),
                "ui": prop.get("ui"),
                "avanzado": prop.get("avanzado", False),
                "invalida": prop.get("invalida", []),
            }
        )
        if ref:
            anidado = definiciones[ref.rsplit("/", 1)[1]] | {"$defs": definiciones}
            campos += describir_campos(anidado, f"{prefijo}{nombre}.")
    return campos


def _ficha(cadena: Cadena) -> dict[str, Any]:
    ejemplos = Path(inspect.getfile(type(cadena))).with_name("ejemplos.json")
    return {
        "id": cadena.id,
        "titulo": cadena.titulo,
        "descripcion": cadena.descripcion,
        "precio": cadena.precio,
        "pasos": [
            {
                "id": p.id,
                "nombre": p.nombre,
                "modelo": p.modelo,
                "modelo_nombre": MODELOS[p.modelo].nombre,
                "precio": MODELOS[p.modelo].precio,
            }
            for p in cadena.pasos
        ],
        "entrada": describir_campos(cadena.Entrada),
        "salida": describir_campos(cadena.Salida),
        "continuaciones": [dataclasses.asdict(c) for c in cadena.continuaciones],
        "ejemplos": json.loads(ejemplos.read_text(encoding="utf-8")),
    }


def _registrar(app: FastAPI, cadena: Cadena, cola: Cola):
    """Las cuatro rutas de la cola de fal.ai, más la estimación de coste."""
    ruta, Entrada = f"/{cadena.id}", cadena.Entrada
    comun = {"tags": [cadena.id]}

    def buscar(request_id: str) -> Peticion:
        p = cola.buscar(cadena, request_id)
        if not p:
            raise HTTPException(404, "No existe esa petición. Se borran al reiniciar el servidor.")
        return p

    def estado(p: Peticion, request: Request, logs=False) -> dict[str, Any]:
        base = f"{str(request.base_url).rstrip('/')}{ruta}/requests/{p.id}"
        r = {
            "status": p.estado,
            "request_id": p.id,
            "response_url": base,
            "status_url": f"{base}/status",
            "cancel_url": f"{base}/cancel",
            "simulated": p.proveedor.simulado,
            "steps": list(p.pasos.values()),
        }
        if p.estado == "IN_QUEUE":
            r["queue_position"] = cola.posicion(p)
        if p.estado == "COMPLETED" and p.error:
            r["error"] = p.error
        if logs:
            r["logs"] = list(p.logs)
        return r

    @app.post(ruta, summary=f"Enviar: {cadena.titulo}", description=cadena.descripcion, **comun)
    def enviar(entrada: Entrada, request: Request):
        return estado(cola.enviar(cadena, entrada), request)

    @app.get(ruta + "/requests/{request_id}/status", summary="Consultar el estado", **comun)
    def consultar(request_id: str, request: Request, logs: bool = False):
        return estado(buscar(request_id), request, logs)

    @app.get(
        ruta + "/requests/{request_id}",
        summary="Recoger el resultado",
        response_model=cadena.Salida,
        **comun,
    )
    def recoger(request_id: str):
        p = buscar(request_id)
        if p.estado != "COMPLETED":
            raise HTTPException(400, "La petición sigue en marcha.")
        if p.error:
            return JSONResponse({"detail": p.error, "partial": p.salida_parcial}, 422)
        return p.salida

    @app.put(ruta + "/requests/{request_id}/cancel", summary="Cancelar", **comun)
    def cancelar(request_id: str):
        p = buscar(request_id)
        if p.estado == "COMPLETED":
            return JSONResponse({"status": "ALREADY_COMPLETED"}, 400)
        p.cancelar.set()
        return JSONResponse({"status": "CANCELLATION_REQUESTED"}, 202)

    @app.post(ruta + "/estimate", summary="Estimar el coste sin gastar", **comun)
    def estimar(entrada: Entrada):
        return {"estimated_cost_usd": cadena.estimar(entrada)}


def crear_app(proveedor: Proveedor, hosts: tuple[str, ...] = ()) -> FastAPI:
    app = FastAPI(title="tomas233: cadenas de vídeo con IA", version="0.1.0")
    cola = Cola(proveedor)

    # El servidor gasta saldo sin pedir contraseña: solo atiende a su propia web y a
    # programas de este equipo, no a otras páginas abiertas en el navegador.
    @app.middleware("http")
    async def mismo_origen(request: Request, call_next):
        origen = request.headers.get("origin")
        if request.method not in ("GET", "HEAD") and origen is not None:
            if urlsplit(origen).netloc != request.headers.get("host"):
                return JSONResponse({"detail": "Origen no permitido."}, 403)
        return await call_next(request)

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", *hosts])

    @app.get("/api/cadenas", tags=["catálogo"], summary="Listar las cadenas")
    def listar():
        return {"simulado": proveedor.simulado, "cadenas": [_ficha(c) for c in CADENAS]}

    @app.post("/api/archivos", tags=["archivos"], summary="Subir una foto o un audio")
    async def subir(request: Request, nombre: str = "archivo"):
        """El archivo va en el cuerpo, con su Content-Type. Devuelve una URL que caduca en 1 hora."""
        tipo = request.headers.get("content-type", "").split(";")[0]
        if not tipo.startswith(("image/", "audio/")) or tipo == "image/svg+xml":
            raise HTTPException(415, "Solo se admiten fotos y audios.")
        datos = bytearray()
        async for trozo in request.stream():
            datos += trozo
            if len(datos) > MAXIMO_SUBIDA:
                raise HTTPException(413, "El archivo pasa de 30 MB.")
        if not datos:
            raise HTTPException(400, "El archivo está vacío.")
        try:
            url = await run_in_threadpool(proveedor.subir, Path(nombre).name, tipo, bytes(datos))
        except ErrorCadena as e:
            raise HTTPException(502, str(e)) from e
        return {"url": url}

    if proveedor.simulado:

        @app.get("/archivos/{clave}", include_in_schema=False)
        def archivo(clave: str):
            if clave not in proveedor.archivos:
                raise HTTPException(404, "El archivo ya no está en memoria.")
            tipo, datos = proveedor.archivos[clave]
            return Response(datos, media_type=tipo)

    for cadena in CADENAS:
        _registrar(app, cadena, cola)

    @app.get("/", include_in_schema=False)
    def inicio():
        return FileResponse(WEB / "index.html")

    app.mount("/web", StaticFiles(directory=WEB), name="web")
    return app
