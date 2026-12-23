"""Qué es una cadena y qué puede hacer mientras se ejecuta."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, ClassVar

from pydantic import BaseModel, Field


class ErrorCadena(Exception):
    """Error que se puede enseñar tal cual a quien usa la cadena."""


class Cancelada(ErrorCadena):
    def __init__(self):
        super().__init__("La petición se ha cancelado.")


class Archivo(BaseModel):
    """Mismo formato de archivo que devuelven los modelos de fal.ai."""

    url: str = Field(description="Enlace para descargar el archivo.")
    content_type: str | None = Field(None, description="Tipo MIME.")
    file_name: str | None = Field(None, description="Nombre del archivo.")
    file_size: int | None = Field(None, description="Tamaño en bytes.")


@dataclass(frozen=True)
class Paso:
    id: str
    nombre: str
    modelo: str  # clave de cadenas.modelos.MODELOS


class Contexto(ABC):
    """Lo que la cola ofrece a una cadena en marcha."""

    @abstractmethod
    def llamar(self, paso: str, argumentos: dict[str, Any]) -> dict[str, Any]:
        """Ejecuta el modelo de un paso y espera su resultado."""

    @abstractmethod
    def saltar(self, paso: str) -> None:
        """Marca un paso que esta petición no necesita."""

    @abstractmethod
    def parcial(self, **salida: Any) -> None:
        """Guarda lo ya pagado, para no perderlo si falla un paso posterior."""


class Cadena(ABC):
    id: ClassVar[str]  # "propietario/nombre", como en fal.ai
    titulo: ClassVar[str]
    descripcion: ClassVar[str]
    precio: ClassVar[str]
    pasos: ClassVar[list[Paso]]
    Entrada: ClassVar[type[BaseModel]]
    Salida: ClassVar[type[BaseModel]]

    @abstractmethod
    def estimar(self, entrada: Any) -> float | None:
        """Coste aproximado en USD, o None si no se puede saber de antemano."""

    @abstractmethod
    def ejecutar(self, entrada: Any, ctx: Contexto) -> BaseModel:
        """Llama a los modelos en orden y devuelve una Salida."""
