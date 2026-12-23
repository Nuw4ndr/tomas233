"""Cola de peticiones en memoria, con los mismos estados que la de fal.ai."""

import logging
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from .base import Cadena, Cancelada, Contexto, ErrorCadena
from .modelos import MODELOS
from .proveedores import Proveedor

MAXIMO_GUARDADAS = 200
registro = logging.getLogger(__name__)


class Peticion(Contexto):
    def __init__(self, cadena: Cadena, entrada: Any, proveedor: Proveedor):
        self.id = str(uuid.uuid4())
        self.cadena = cadena
        self.entrada = entrada
        self.proveedor = proveedor
        self.estado = "IN_QUEUE"
        self.salida: dict[str, Any] | None = None
        self.salida_parcial: dict[str, Any] = {}
        self.error: str | None = None
        self.cancelar = threading.Event()
        self.logs: list[dict[str, str]] = []
        self.pasos = {
            p.id: {
                "id": p.id,
                "name": p.nombre,
                "model": p.modelo,
                "status": "PENDING",
                "seconds": None,
            }
            for p in cadena.pasos
        }

    # --- lo que usa la cadena ---

    def llamar(self, paso, argumentos):
        if self.cancelar.is_set():
            raise Cancelada()
        info = self.pasos[paso]
        info["status"] = "IN_PROGRESS"
        inicio = time.monotonic()
        try:
            resultado = self.proveedor.llamar(
                info["model"], argumentos, self.cancelar, self.log
            )
        except Exception:
            info["status"] = "FAILED"
            raise
        finally:
            # Un paso puede llamarse más de una vez: se suma el tiempo.
            info["seconds"] = round((info["seconds"] or 0) + time.monotonic() - inicio, 1)
        info["status"] = "COMPLETED"
        self.log(f"{MODELOS[info['model']].nombre}: listo en {info['seconds']} s")
        return resultado

    def saltar(self, paso):
        self.pasos[paso]["status"] = "SKIPPED"

    def parcial(self, **salida):
        self.salida_parcial.update(salida)

    # --- lo que usa la cola ---

    def log(self, mensaje: str):
        self.logs.append(
            {"message": mensaje, "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        )

    def ejecutar(self):
        try:
            if self.cancelar.is_set():
                raise Cancelada()
            self.estado = "IN_PROGRESS"
            salida = self.cadena.ejecutar(self.entrada, self)
            self.salida = salida.model_dump(mode="json")
        except ErrorCadena as e:
            self.error = str(e)
        except Exception:
            registro.exception("Error inesperado en %s", self.cadena.id)
            self.error = "Error inesperado en la cadena. El detalle está en la terminal."
        if self.error:
            self.log(self.error)
        self.estado = "COMPLETED"


class Cola:
    def __init__(self, proveedor: Proveedor, simultaneas: int = 2):
        self.proveedor = proveedor
        self._peticiones: dict[str, Peticion] = {}
        self._hilos = ThreadPoolExecutor(simultaneas, thread_name_prefix="cadena")

    def enviar(self, cadena: Cadena, entrada: Any) -> Peticion:
        p = Peticion(cadena, entrada, self.proveedor)
        self._peticiones[p.id] = p
        terminadas = [k for k, v in list(self._peticiones.items()) if v.estado == "COMPLETED"]
        for clave in terminadas[: max(0, len(self._peticiones) - MAXIMO_GUARDADAS)]:
            self._peticiones.pop(clave, None)
        self._hilos.submit(p.ejecutar)
        return p

    def buscar(self, cadena: Cadena, id: str) -> Peticion | None:
        p = self._peticiones.get(id)
        return p if p and p.cadena is cadena else None

    def posicion(self, peticion: Peticion) -> int:
        en_cola = [p for p in list(self._peticiones.values()) if p.estado == "IN_QUEUE"]
        return en_cola.index(peticion) if peticion in en_cola else 0
