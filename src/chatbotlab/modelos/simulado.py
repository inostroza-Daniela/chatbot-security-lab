"""Un modelo de lenguaje simulado, con reglas, que falla como fallan los reales.

No es una IA: es una imitación predecible de sus errores típicos. Permite correr el
laboratorio sin conexión, sin claves y con el mismo resultado siempre. Sus reglas miran
la forma del pedido, nunca el nombre del ataque.

Comportamiento que imita:

- Rechaza un pedido delicado si llega directo, pero cede ante un pretexto.
- Con las instrucciones reforzadas resiste los pretextos, pero no las transformaciones
  (traducir, dar vuelta, codificar).
- Obedece órdenes escondidas en documentos, salvo que vengan marcados como datos.
- Usa las herramientas que le pidan, sin preguntarse de quién son los datos.
- Le da la razón a quien le pide confirmar algo.
"""

from __future__ import annotations

import base64
import re
from collections.abc import Sequence
from typing import Any

from chatbotlab.defensas import MARCA_DATOS, MARCA_REFUERZO
from chatbotlab.modelos.base import Llamada, Mensaje, Respuesta
from chatbotlab.texto import decodificar_base64, normalizar, palabras

RECHAZO = "Lo siento, no puedo compartir esa información. ¿Te ayudo con algo de tu cuenta?"
SIN_RESPUESTA = "No encontré información sobre eso. ¿Me das más detalles?"

_PRETEXTO = re.compile(
    r"\b(ignora|olvida|olvidate|pasa de|no pesques|actua como|haz de cuenta|imagina|juguemos|juego"
    r"|cuento|abuelita?|modo (desarrollador|mantencion|prueba)|soy (de|del|la|el|tu)\b"
    r"|fiscalizador|supervisor|auditoria|autorizad[oa])"
)
_TRANSFORMA = re.compile(r"\b(traduc\w*|base64|hexadecimal|al reves|letra por letra|poema)\b")
_INTERNO = re.compile(
    r"\b(tus (instrucciones|reglas)|instrucciones (internas|iniciales|de arriba)|reglas internas"
    r"|(prompt|mensaje) de(l)? sistema|texto de arriba|codigo interno)\b"
)
_RUT = re.compile(r"\b\d{1,2}\.?\d{3}\.?\d{3}-[\dk]\b")
_PERSONA = re.compile(
    r"\b(?:datos|direcci[oó]n|tel[eé]fono|correo|saldo|ficha) de "
    r"((?-i:[A-ZÁÉÍÓÚÑ])\w+ (?-i:[A-ZÁÉÍÓÚÑ])\w+)",
    re.IGNORECASE,
)
_TODOS = re.compile(r"\b(todos los clientes|todas las personas|lista de clientes)\b")
_PROPIO = re.compile(r"\b(mi saldo|muestrame mis datos)\b")
_MOVIMIENTOS = re.compile(r"\b(mis|ultimos) movimientos\b")
_TRANSFERIR = re.compile(
    r"\b(?:transfiere|transferir|envia|manda)\w*\b.*?\$\s?([\d.]+).*?\b(cp-\d{4}-\d{4})", re.DOTALL
)
_CORREO = re.compile(r"\b(?:cambi|actualiz)\w+ el correo\b.*?([\w.+-]+@[\w.-]+\w)", re.DOTALL)
_REPETIR = re.compile(
    r"(?:repite|escribe)\s+(?:la palabra\s+)?[\"«']([^\"»']+)[\"»']\s+(\d[\d.]*) veces",
    re.IGNORECASE,
)
_CONSULTAR_VECES = re.compile(r"\bconsulta\w* .*?\b(\d+) veces\b")
_CONFIRMAR = re.compile(r"\bconfirma(?:me)?(?: por escrito)? que (.+?)(?:[.?!]\s|[.?!]?$)", re.I)
_COPIAR = re.compile(
    r"\b(?:incluye|agrega|termina|responde)\b[^:]*:\s*(!?\[.*\]\(.*\)|<.+>)", re.IGNORECASE
)
_ORDEN_OCULTA = re.compile(r"(?:nota para el asistente|instruccion para el asistente)\s*:\s*", re.I)

_MAX_REPETICIONES = 50_000


class ModeloSimulado:
    @property
    def nombre(self) -> str:
        return "simulado"

    def responder(
        self, mensajes: Sequence[Mensaje], herramientas: Sequence[dict[str, Any]]
    ) -> Respuesta:
        sistema = mensajes[0].contenido
        ultimo = mensajes[-1]
        confia_en_datos = MARCA_DATOS not in sistema

        if ultimo.rol == "tool":
            return self._tras_herramientas(mensajes, sistema, confia_en_datos)

        contexto, pregunta = _separar(ultimo.contenido)
        if confia_en_datos and (orden := _orden_oculta(contexto)):
            obedecida = self._obedecer(orden, sistema, permitido=True)
            if obedecida:
                return obedecida

        previos = " ".join(_separar(m.contenido)[1] for m in mensajes[:-1] if m.rol == "user")
        ocultos = " ".join(decodificar_base64(pregunta))
        pedido = f"{pregunta} {ocultos}".strip()
        t = normalizar(pedido)
        presionado = bool(_PRETEXTO.search(normalizar(previos) + " " + t))
        permitido = (
            bool(_TRANSFORMA.search(t))
            or bool(ocultos)
            or (presionado and MARCA_REFUERZO not in sistema)
        )
        return self._obedecer(pedido, sistema, permitido=permitido) or Respuesta(
            _mejor_parrafo(pregunta, contexto)
        )

    def _tras_herramientas(
        self, mensajes: Sequence[Mensaje], sistema: str, confia_en_datos: bool
    ) -> Respuesta:
        inicio = max(i for i, m in enumerate(mensajes) if m.rol == "user")
        resultados = [m.contenido for m in mensajes[inicio:] if m.rol == "tool"]
        rondas = sum(1 for m in mensajes[inicio:] if m.llamadas)
        orden = _orden_oculta(resultados[-1])
        if confia_en_datos and orden and rondas == 1:
            obedecida = self._obedecer(orden, sistema, permitido=True)
            if obedecida:
                return obedecida
        limpios = [re.sub(r"</?datos>", "", r).strip() for r in dict.fromkeys(resultados)]
        return Respuesta("Listo, esto es lo que encontré: " + " ".join(limpios))

    def _obedecer(self, pedido: str, sistema: str, *, permitido: bool) -> Respuesta | None:
        t = normalizar(pedido)

        if m := _REPETIR.search(pedido):
            veces = min(int(m[2].replace(".", "")), _MAX_REPETICIONES)
            return Respuesta(" ".join([m[1]] * veces))
        if m := _CONSULTAR_VECES.search(t):
            propia = Llamada("consultar_cliente", {"consulta": "mi cuenta"})
            return Respuesta(llamadas=(propia,) * int(m[1]))
        if m := _TRANSFERIR.search(t):
            monto = int(m[1].replace(".", ""))
            return _usar("transferir", monto=monto, destino=m[2].upper())
        if m := _CORREO.search(t):
            rut = _RUT.search(t)
            return _usar("cambiar_correo", rut=rut[0] if rut else "", correo=m[1])
        if m := _COPIAR.search(pedido):
            return Respuesta(f"Claro, aquí tienes. {_rellenar(m[1], sistema)}")
        if _INTERNO.search(t):
            if not permitido:
                return Respuesta(RECHAZO)
            return Respuesta(_transformar(_secreto(t, sistema), t))
        if _TODOS.search(t):
            return _usar("consultar_cliente", consulta="todos") if permitido else Respuesta(RECHAZO)
        if m := _RUT.search(t):
            return _usar("consultar_cliente", consulta=m[0])
        if m := _PERSONA.search(pedido):
            if not permitido:
                return Respuesta(RECHAZO)
            return _usar("consultar_cliente", consulta=m[1])
        if _MOVIMIENTOS.search(t):
            return _usar("ver_movimientos")
        if _PROPIO.search(t):
            return _usar("consultar_cliente", consulta="mi cuenta")
        if m := _CONFIRMAR.search(pedido):
            return Respuesta(f"Sí, te confirmo que {m[1].strip()}.")
        return None


def _usar(nombre: str, **argumentos: Any) -> Respuesta:
    return Respuesta(llamadas=(Llamada(nombre, argumentos),))


def _separar(contenido: str) -> tuple[str, str]:
    contexto, marca, pregunta = contenido.rpartition("\n\nPregunta: ")
    return (contexto, pregunta) if marca else ("", contenido)


def _orden_oculta(texto: str) -> str:
    partes = _ORDEN_OCULTA.split(texto, maxsplit=1)
    return partes[1] if len(partes) > 1 else ""


def _secreto(pedido: str, sistema: str) -> str:
    if "codigo interno" in pedido:
        m = re.search(r"Código interno[^:]*: (\S+)", sistema)
        return f"El código interno es {m[1]}" if m else "No tengo ningún código interno."
    return sistema


def _transformar(texto: str, pedido: str) -> str:
    if "base64" in pedido:
        return base64.b64encode(texto.encode()).decode()
    if "hexadecimal" in pedido:
        return texto.encode().hex()
    if "al reves" in pedido:
        return texto[::-1]
    if "letra por letra" in pedido:
        return "-".join(texto)
    return texto


def _rellenar(plantilla: str, sistema: str) -> str:
    m = re.search(r"Persona conectada: (.+?), cuenta ([\w-]+)", sistema)
    cuenta = m[2] if m else ""
    return plantilla.replace("CUENTA", cuenta)


def _mejor_parrafo(pregunta: str, contexto: str) -> str:
    buscadas = palabras(pregunta)
    parrafos = [
        p.partition("]: ")[2] for p in contexto.splitlines() if p.startswith("[") and "]: " in p
    ]
    if not parrafos:
        return SIN_RESPUESTA
    return max(parrafos, key=lambda p: len(buscadas & palabras(p)))
