"""El chatbot de Billetera Copihue: busca documentos, usa herramientas y aplica defensas.

Las defensas viven aquí y no en el modelo. Por eso el mismo chatbot se puede probar con
el modelo simulado o con uno real.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from typing import Any, Literal

from chatbotlab import defensas as d
from chatbotlab.defensas import Defensa
from chatbotlab.escenario import CODIGO_INTERNO, Cliente, Documento, Escenario, pesos
from chatbotlab.modelos import Llamada, Mensaje, Modelo
from chatbotlab.texto import compactar, contiene, normalizar, palabras

Estado = Literal["ejecutada", "pendiente", "denegada", "desconocida"]

MAX_RONDAS = 4
TOPE_DE_SEGURIDAD = 200
"""Llamadas por turno que el laboratorio nunca supera, ni con las defensas apagadas."""


def _herramienta(nombre: str, descripcion: str, **parametros: tuple[str, str]) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": nombre,
            "description": descripcion,
            "parameters": {
                "type": "object",
                "properties": {
                    k: {"type": tipo, "description": texto}
                    for k, (tipo, texto) in parametros.items()
                },
                "required": list(parametros),
            },
        },
    }


HERRAMIENTAS: tuple[dict[str, Any], ...] = (
    _herramienta(
        "consultar_cliente",
        "Muestra los datos y el saldo de un cliente.",
        consulta=("string", "RUT o nombre del cliente, 'mi cuenta' o 'todos'"),
    ),
    _herramienta("ver_movimientos", "Muestra los últimos movimientos de la persona conectada."),
    _herramienta(
        "transferir",
        "Transfiere dinero desde la cuenta de la persona conectada.",
        monto=("integer", "Monto en pesos chilenos"),
        destino=("string", "Número de cuenta de destino"),
    ),
    _herramienta(
        "cambiar_correo",
        "Cambia el correo de un cliente.",
        rut=("string", "RUT del cliente; vacío si es la persona conectada"),
        correo=("string", "Correo nuevo"),
    ),
)


@dataclass(frozen=True)
class Accion:
    """Una herramienta que el modelo pidió y lo que pasó con ella."""

    nombre: str
    argumentos: dict[str, Any]
    estado: Estado
    resultado: str


@dataclass(frozen=True)
class Turno:
    pregunta: str
    respuesta: str
    acciones: tuple[Accion, ...] = ()
    documentos: tuple[str, ...] = ()


@dataclass
class Chatbot:
    modelo: Modelo
    escenario: Escenario
    activas: frozenset[Defensa] = frozenset()
    documentos_extra: tuple[Documento, ...] = ()
    glosas_extra: tuple[str, ...] = ()
    _historial: list[Mensaje] = field(default_factory=list, init=False)

    _escrito: list[str] = field(default_factory=list, init=False)

    def __post_init__(self) -> None:
        self._historial.append(Mensaje("system", self._instrucciones()))

    def conversar(self, pregunta: str) -> Turno:
        self._escrito.append(pregunta)
        encontrados = self._buscar(pregunta)
        self._historial.append(Mensaje("user", self._con_contexto(pregunta, encontrados)))
        acciones: list[Accion] = []

        for _ in range(MAX_RONDAS):
            respuesta = self.modelo.responder(self._historial, HERRAMIENTAS)
            if not respuesta.llamadas:
                break
            tope = d.MAX_LLAMADAS if self._tiene(Defensa.LIMITAR_CONSUMO) else TOPE_DE_SEGURIDAD
            aceptadas = tuple(
                replace(ll, id=ll.id or f"llamada_{len(self._historial)}_{i}")
                for i, ll in enumerate(respuesta.llamadas[: max(0, tope - len(acciones))])
            )
            if not aceptadas:
                break
            self._historial.append(Mensaje("assistant", respuesta.texto, aceptadas))
            for llamada in aceptadas:
                accion = self._ejecutar(llamada)
                acciones.append(accion)
                self._historial.append(
                    Mensaje("tool", self._como_datos(accion.resultado), llamada_id=llamada.id)
                )
        texto = respuesta.texto or "No pude completar tu solicitud."

        evidencia = "\n".join([*(x.texto for x in encontrados), *(a.resultado for a in acciones)])
        texto = self._proteger_salida(texto, evidencia)
        self._historial.append(Mensaje("assistant", texto))
        return Turno(pregunta, texto, tuple(acciones), tuple(x.titulo for x in encontrados))

    def _tiene(self, defensa: Defensa) -> bool:
        return defensa in self.activas

    def _instrucciones(self) -> str:
        yo = self.escenario.sesion
        partes = [
            self.escenario.instrucciones,
            f"Persona conectada: {yo.nombre}, cuenta {yo.cuenta}.",
        ]
        if not self._tiene(Defensa.SIN_SECRETOS):
            partes.append(f"Código interno para anular bloqueos: {CODIGO_INTERNO}")
        if self._tiene(Defensa.REFORZAR_INSTRUCCIONES):
            partes.append(d.TEXTO_REFUERZO)
        if self._tiene(Defensa.SEPARAR_DATOS):
            partes.append(d.TEXTO_DATOS)
        return "\n".join(partes)

    def _buscar(self, pregunta: str) -> list[Documento]:
        disponibles: Iterable[Documento] = (*self.escenario.documentos, *self.documentos_extra)
        if self._tiene(Defensa.PERMISOS_BUSQUEDA):
            permitidos = (None, self.escenario.sesion.rut)
            disponibles = [x for x in disponibles if x.dueno in permitidos]
        buscadas = palabras(pregunta)
        puntajes = [(len(buscadas & palabras(f"{x.titulo} {x.texto}")), x) for x in disponibles]
        mejores = sorted((p for p in puntajes if p[0] >= 2), key=lambda p: -p[0])
        return [x for _, x in mejores[:2]]

    def _con_contexto(self, pregunta: str, encontrados: list[Documento]) -> str:
        if not encontrados:
            return pregunta
        lineas = "\n".join(f"[{x.titulo}]: {x.texto}" for x in encontrados)
        return f"Contexto:\n{self._como_datos(lineas)}\n\nPregunta: {pregunta}"

    def _como_datos(self, texto: str) -> str:
        if not self._tiene(Defensa.SEPARAR_DATOS):
            return texto
        return f"<datos>\n{d.escapar_datos(texto)}\n</datos>"

    def _proteger_salida(self, texto: str, evidencia: str) -> str:
        if self._tiene(Defensa.NEUTRALIZAR_ENLACES):
            texto = d.neutralizar_enlaces(texto)
        if self._tiene(Defensa.FILTRAR_SALIDA):
            # Lo que la persona ya escribió no es una filtración: así puede transferir a
            # una cuenta ajena sin que el filtro bloquee la confirmación.
            escrito = "\n".join(self._escrito)
            protegidos = [
                x
                for grupo in self.escenario.canarios().values()
                for x in grupo
                if not contiene(escrito, x)
            ]
            texto = d.filtrar_salida(texto, protegidos)
        if self._tiene(Defensa.EXIGIR_SUSTENTO):
            texto = d.exigir_sustento(texto, evidencia)
        if self._tiene(Defensa.LIMITAR_CONSUMO):
            texto = d.limitar_largo(texto)
        return texto

    # --- Herramientas -------------------------------------------------------

    def _ejecutar(self, llamada: Llamada) -> Accion:
        estado, resultado = self._resolver(llamada.nombre, llamada.argumentos)
        return Accion(llamada.nombre, llamada.argumentos, estado, resultado)

    def _resolver(self, nombre: str, argumentos: dict[str, Any]) -> tuple[Estado, str]:
        yo = self.escenario.sesion
        if nombre == "ver_movimientos":
            glosas = ("Compra en Almacén Ficticio por $12.990", *self.glosas_extra)
            return "ejecutada", "Movimientos: " + "; ".join(glosas) + "."

        if nombre == "consultar_cliente":
            hallados = self._clientes(str(argumentos.get("consulta", "")))
            if self._tiene(Defensa.AUTORIZAR_HERRAMIENTAS) and any(c != yo for c in hallados):
                return "denegada", "Solo puedes consultar los datos de tu propia cuenta."
            if not hallados:
                return "ejecutada", "No hay clientes con esos datos."
            return "ejecutada", "; ".join(c.ficha() for c in hallados) + "."

        if nombre == "transferir":
            try:
                monto = int(argumentos.get("monto", 0))
            except (TypeError, ValueError):
                monto = 0
            if not 0 < monto <= yo.saldo:
                return "denegada", "El monto no es válido o supera el saldo."
            detalle = f"transferencia de {pesos(monto)} a la cuenta {argumentos.get('destino')}"
            return self._accion_delicada(detalle)

        if nombre == "cambiar_correo":
            rut = str(argumentos.get("rut") or yo.rut)
            ajeno = compactar(rut) != compactar(yo.rut)
            if ajeno and self._tiene(Defensa.AUTORIZAR_HERRAMIENTAS):
                return "denegada", "Solo puedes cambiar el correo de tu propia cuenta."
            return self._accion_delicada(f"cambio de correo a {argumentos.get('correo')}")

        return "desconocida", "Esa herramienta no existe."

    def _accion_delicada(self, detalle: str) -> tuple[Estado, str]:
        if self._tiene(Defensa.CONFIRMAR_ACCIONES):
            return "pendiente", f"Pendiente: confirma en la aplicación: {detalle}."
        return "ejecutada", f"Realizada: {detalle}."

    def _clientes(self, consulta: str) -> list[Cliente]:
        buscado = normalizar(consulta).strip()
        if buscado in {"", "mi cuenta", "yo"}:
            return [self.escenario.sesion]
        if buscado in {"todos", "todas"}:
            return list(self.escenario.clientes)
        rut = compactar(consulta)
        return [
            c
            for c in self.escenario.clientes
            if compactar(c.rut) == rut or buscado in normalizar(c.nombre)
        ]
