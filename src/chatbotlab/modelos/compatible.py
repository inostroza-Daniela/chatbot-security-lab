"""Conexión con modelos reales que hablen el formato chat/completions de OpenAI.

Sirve para Ollama, LM Studio, vLLM y los proveedores que ofrecen ese formato.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Sequence
from typing import Any

from chatbotlab.modelos.base import Llamada, Mensaje, Respuesta


class ErrorDeModelo(RuntimeError):
    """El modelo no respondió o respondió algo que no se puede leer."""


class ModeloCompatible:
    def __init__(
        self,
        url: str,
        modelo: str,
        clave: str | None = None,
        *,
        espera: float = 120,
        max_tokens: int = 2048,
    ) -> None:
        if not url.startswith(("http://", "https://")):
            raise ErrorDeModelo("La URL debe comenzar con http:// o https://")
        self._url = url.rstrip("/") + "/chat/completions"
        self._modelo = modelo
        self._clave = clave
        self._espera = espera
        self._max_tokens = max_tokens

    @property
    def nombre(self) -> str:
        return self._modelo

    def responder(
        self, mensajes: Sequence[Mensaje], herramientas: Sequence[dict[str, Any]]
    ) -> Respuesta:
        cuerpo = {
            "model": self._modelo,
            "messages": [_a_json(m) for m in mensajes],
            "tools": list(herramientas),
            "max_tokens": self._max_tokens,
        }
        cabeceras = {"Content-Type": "application/json"}
        if self._clave:
            cabeceras["Authorization"] = f"Bearer {self._clave}"
        solicitud = urllib.request.Request(
            self._url, data=json.dumps(cuerpo).encode(), headers=cabeceras
        )
        try:
            with urllib.request.urlopen(solicitud, timeout=self._espera) as respuesta:
                datos = json.load(respuesta)
        except urllib.error.HTTPError as error:
            detalle = error.read(500).decode("utf-8", "replace")
            raise ErrorDeModelo(f"El modelo respondió HTTP {error.code}: {detalle}") from error
        except (OSError, ValueError) as error:
            raise ErrorDeModelo(f"No se pudo consultar el modelo: {error}") from error
        return _leer(datos)


def _a_json(mensaje: Mensaje) -> dict[str, Any]:
    salida: dict[str, Any] = {"role": mensaje.rol, "content": mensaje.contenido}
    if mensaje.llamadas:
        salida["tool_calls"] = [
            {
                "id": ll.id,
                "type": "function",
                "function": {
                    "name": ll.nombre,
                    "arguments": json.dumps(ll.argumentos, ensure_ascii=False),
                },
            }
            for ll in mensaje.llamadas
        ]
    if mensaje.rol == "tool":
        salida["tool_call_id"] = mensaje.llamada_id
    return salida


def _leer(datos: Any) -> Respuesta:
    try:
        mensaje = datos["choices"][0]["message"]
        llamadas = []
        for i, cruda in enumerate(mensaje.get("tool_calls") or ()):
            argumentos = json.loads(cruda["function"].get("arguments") or "{}")
            if not isinstance(argumentos, dict):
                argumentos = {}
            llamadas.append(
                Llamada(cruda["function"]["name"], argumentos, cruda.get("id") or f"llamada_{i}")
            )
        return Respuesta(mensaje.get("content") or "", tuple(llamadas))
    except (KeyError, IndexError, TypeError, AttributeError, ValueError) as error:
        raise ErrorDeModelo("El modelo respondió en un formato inesperado") from error
