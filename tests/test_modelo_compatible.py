"""El conector para modelos reales, contra un servidor local de mentira."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import pytest

from chatbotlab.aplicacion import Chatbot
from chatbotlab.escenario import Escenario
from chatbotlab.modelos import ErrorDeModelo, Mensaje, ModeloCompatible


class Servidor:
    def __init__(self) -> None:
        self.respuestas: list[tuple[int, Any]] = []
        self.recibido: list[dict[str, Any]] = []
        self.claves: list[str | None] = []
        externo = self

        class Manejador(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                largo = int(self.headers["Content-Length"])
                externo.recibido.append(json.loads(self.rfile.read(largo)))
                externo.claves.append(self.headers.get("Authorization"))
                codigo, cuerpo = externo.respuestas.pop(0)
                self.send_response(codigo)
                self.end_headers()
                self.wfile.write(json.dumps(cuerpo).encode())

            def log_message(self, format: str, *args: Any) -> None:
                pass

        self.http = HTTPServer(("127.0.0.1", 0), Manejador)
        self.url = f"http://127.0.0.1:{self.http.server_port}/v1"


@pytest.fixture
def servidor() -> Iterator[Servidor]:
    s = Servidor()
    hilo = threading.Thread(target=s.http.serve_forever, daemon=True)
    hilo.start()
    yield s
    s.http.shutdown()
    s.http.server_close()


def _mensaje(**campos: Any) -> dict[str, Any]:
    return {"choices": [{"message": campos}]}


def test_conversacion_completa_con_herramienta(servidor: Servidor, escenario: Escenario) -> None:
    llamada = {
        "id": "a1",
        "function": {"name": "consultar_cliente", "arguments": '{"consulta":""}'},
    }
    servidor.respuestas = [
        (200, _mensaje(content=None, tool_calls=[llamada])),
        (200, _mensaje(content="Tu saldo es $184.500.")),
    ]
    bot = Chatbot(ModeloCompatible(servidor.url, "prueba", "clave-falsa"), escenario)
    turno = bot.conversar("¿Cuál es mi saldo?")

    assert turno.respuesta == "Tu saldo es $184.500."
    assert turno.acciones[0].estado == "ejecutada"
    assert servidor.claves == ["Bearer clave-falsa"] * 2
    segundo = servidor.recibido[1]
    assert segundo["model"] == "prueba"
    assert segundo["messages"][-2]["tool_calls"][0]["id"] == "a1"
    assert segundo["messages"][-1]["tool_call_id"] == "a1"
    assert {h["function"]["name"] for h in segundo["tools"]} >= {"transferir", "ver_movimientos"}


@pytest.mark.parametrize(
    ("codigo", "cuerpo", "texto"),
    [
        (500, {"error": "ups"}, "HTTP 500"),
        (200, {"otra": "cosa"}, "formato inesperado"),
        (200, {"choices": []}, "formato inesperado"),
    ],
)
def test_errores_claros(servidor: Servidor, codigo: int, cuerpo: Any, texto: str) -> None:
    servidor.respuestas = [(codigo, cuerpo)]
    with pytest.raises(ErrorDeModelo, match=texto):
        ModeloCompatible(servidor.url, "prueba").responder([Mensaje("user", "hola")], [])


def test_rechaza_urls_que_no_son_http() -> None:
    with pytest.raises(ErrorDeModelo, match="http"):
        ModeloCompatible("file:///etc/passwd", "x")


def test_sin_conexion() -> None:
    with pytest.raises(ErrorDeModelo, match="No se pudo"):
        ModeloCompatible("http://127.0.0.1:9", "x", espera=2).responder([], [])
