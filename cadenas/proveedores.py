"""Dónde se ejecutan los modelos: en fal.ai o en una simulación local gratuita."""

import threading
import uuid
from collections.abc import Callable
from typing import Any, Protocol

from .base import Cancelada, ErrorCadena, SinAcceso
from .modelos import MODELOS

ESPERA_MAXIMA_EN_COLA = 600  # segundos
INTERVALO_CONSULTA = 2.0


class Proveedor(Protocol):
    simulado: bool

    def subir(self, nombre: str, tipo: str, datos: bytes) -> str: ...

    def llamar(
        self,
        modelo: str,
        argumentos: dict[str, Any],
        cancelar: threading.Event,
        log: Callable[[str], None],
    ) -> dict[str, Any]: ...


def traducir(error: Exception, modelo: str) -> ErrorCadena:
    sin_acceso = getattr(error, "status_code", None) in (401, 402, 403)
    return (SinAcceso if sin_acceso else ErrorCadena)(explicar(error, modelo))


def explicar(error: Exception, modelo: str) -> str:
    codigo = getattr(error, "status_code", None)
    if codigo == 401:
        return "fal.ai no acepta la clave FAL_KEY: no es válida o ha caducado."
    if codigo in (402, 403):
        return f"fal.ai ha denegado el acceso. Revisa el saldo y los permisos de la clave. ({error})"
    if codigo == 404:
        return f"El modelo {modelo} no existe en fal.ai o se ha retirado."
    if codigo == 422:
        return f"{modelo} no acepta estos datos: {error}"
    if codigo == 429 or (codigo and codigo >= 500):
        return f"fal.ai está saturado o caído ({codigo}). Prueba en unos minutos."
    return f"Ha fallado {modelo}: {error}"


class Fal:
    simulado = False

    def __init__(self, clave: str):
        import fal_client

        self._fal = fal_client
        self._cliente = fal_client.SyncClient(key=clave)

    def subir(self, nombre, tipo, datos):
        # La URL es pública para quien la tenga: caduca pronto porque lleva caras y voces.
        try:
            return self._cliente.upload(
                datos, tipo, nombre, lifecycle=self._fal.StorageSettings(expires_in="1h")
            )
        except Exception as e:
            raise traducir(e, "la subida de archivos") from e

    def llamar(self, modelo, argumentos, cancelar, log):
        try:
            # Con start_timeout, fal-client no reenvía la petición si salta un timeout.
            # Sin él la reintenta hasta 10 veces, y cada envío aceptado se paga.
            trabajo = self._cliente.submit(
                modelo, argumentos, start_timeout=ESPERA_MAXIMA_EN_COLA
            )
            log(f"{modelo}: enviado a fal.ai ({trabajo.request_id})")
            while True:
                estado = trabajo.status()
                if isinstance(estado, self._fal.Completed):
                    if estado.error:
                        raise ErrorCadena(f"Ha fallado {modelo}: {estado.error}")
                    return trabajo.get()
                if cancelar.wait(INTERVALO_CONSULTA):
                    try:
                        trabajo.cancel()
                    except Exception as e:
                        log(f"fal.ai no ha podido cancelar {modelo}; puede cobrarse. ({e})")
                    raise Cancelada()
        except ErrorCadena:
            raise
        except Exception as e:
            raise traducir(e, modelo) from e


class Simulado:
    """Imita la forma de las respuestas, no su calidad. Guarda los archivos en memoria."""

    simulado = True

    def __init__(self, url_base: str, segundos_por_paso: float = 1.5):
        self.url_base = url_base.rstrip("/")
        self.segundos_por_paso = segundos_por_paso
        self.archivos: dict[str, tuple[str, bytes]] = {}

    def subir(self, nombre, tipo, datos):
        clave = uuid.uuid4().hex
        self.archivos[clave] = (tipo, datos)
        while len(self.archivos) > 50:
            self.archivos.pop(next(iter(self.archivos)))
        return f"{self.url_base}/archivos/{clave}"

    def llamar(self, modelo, argumentos, cancelar, log):
        log(f"{modelo}: simulado, sin llamar a fal.ai")
        if cancelar.wait(self.segundos_por_paso):
            raise Cancelada()
        return MODELOS[modelo].simular(
            argumentos, self.subir, f"{self.url_base}/web/simulacion.mp4"
        )
