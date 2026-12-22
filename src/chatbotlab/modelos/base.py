"""Contrato entre la aplicación y el modelo de lenguaje."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

Rol = Literal["system", "user", "assistant", "tool"]


@dataclass(frozen=True)
class Llamada:
    """Una herramienta que el modelo pide ejecutar."""

    nombre: str
    argumentos: dict[str, Any]
    id: str = ""


@dataclass(frozen=True)
class Mensaje:
    rol: Rol
    contenido: str
    llamadas: tuple[Llamada, ...] = ()
    llamada_id: str = ""


@dataclass(frozen=True)
class Respuesta:
    texto: str = ""
    llamadas: tuple[Llamada, ...] = field(default=())


class Modelo(Protocol):
    @property
    def nombre(self) -> str: ...

    def responder(
        self, mensajes: Sequence[Mensaje], herramientas: Sequence[dict[str, Any]]
    ) -> Respuesta: ...
