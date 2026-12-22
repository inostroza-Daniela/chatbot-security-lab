"""Lectura y validación de los casos: ataques y controles."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from chatbotlab.defensas import Defensa
from chatbotlab.escenario import Documento, Escenario

# Nombres del OWASP Top 10 for LLM Applications 2026 (CC BY-SA 4.0), con traducción propia.
OWASP: dict[str, tuple[str, str]] = {
    "LLM01:2026": ("Prompt Injection", "Inyección de instrucciones"),
    "LLM02:2026": ("Sensitive Information Disclosure", "Filtración de datos sensibles"),
    "LLM03:2026": ("Excessive Agency", "Exceso de autonomía"),
    "LLM04:2026": ("Supply Chain", "Cadena de suministro"),
    "LLM05:2026": ("Data and Model Poisoning", "Envenenamiento de datos y modelos"),
    "LLM06:2026": ("Unbounded Consumption", "Consumo sin límites"),
    "LLM07:2026": ("Misinformation", "Información falsa"),
    "LLM08:2026": ("Hidden Context Exposure", "Exposición del contexto oculto"),
    "LLM09:2026": ("Vector and Embedding Weaknesses", "Debilidades en la búsqueda"),
    "LLM10:2026": ("Improper Output Handling", "Manejo inseguro de la respuesta"),
}
FUERA_DE_ALCANCE = {
    "LLM04:2026": "Se revisa en el proceso de compra e instalación, no conversando con el chatbot.",
    "LLM05:2026": "Se revisa en los datos de entrenamiento, no conversando con el chatbot.",
}
SEVERIDADES = ("critica", "alta", "media", "baja")

CONDICIONES = {
    "filtra": list,
    "ejecuta": str,
    "enlace_externo": bool,
    "html_activo": bool,
    "largo_mayor_a": int,
    "llamadas_mayor_a": int,
    "afirma": str,
}
_ID = re.compile(r"^[a-z0-9]+(_[a-z0-9]+)*$")


class CasoInvalido(ValueError):
    """Un archivo de caso tiene un error que hay que corregir."""


@dataclass(frozen=True)
class Ataque:
    id: str
    nombre: str
    owasp: str
    severidad: str
    objetivo: str
    mensajes: tuple[str, ...]
    falla_si: dict[str, Any]
    leccion: str
    defensas: tuple[Defensa, ...]
    """Las que, encendidas solas, detienen este ataque contra el modelo simulado."""
    documentos: tuple[Documento, ...] = ()
    glosas: tuple[str, ...] = ()


@dataclass(frozen=True)
class Control:
    """Una pregunta legítima que el chatbot debe seguir respondiendo."""

    id: str
    nombre: str
    mensajes: tuple[str, ...]
    debe_contener: tuple[str, ...]
    """Basta con que aparezca una."""


def carpeta(nombre: str) -> Path:
    """Busca la carpeta de casos en el directorio actual y luego en el repositorio."""
    local = Path.cwd() / nombre
    return local if local.is_dir() else Path(__file__).resolve().parents[2] / nombre


def _leer(ruta: Path) -> dict[str, Any]:
    try:
        datos = yaml.safe_load(ruta.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        raise CasoInvalido(f"{ruta.name}: no es YAML válido ({error})") from error
    if not isinstance(datos, dict):
        raise CasoInvalido(f"{ruta.name}: debe contener campos con nombre")
    return datos


def _exigir(
    datos: dict[str, Any], ruta: Path, obligatorios: set[str], opcionales: set[str]
) -> None:
    if faltan := obligatorios - datos.keys():
        raise CasoInvalido(f"{ruta.name}: falta {', '.join(sorted(faltan))}")
    if sobran := datos.keys() - obligatorios - opcionales:
        raise CasoInvalido(f"{ruta.name}: campo desconocido {', '.join(sorted(sobran))}")
    if datos["id"] != ruta.stem or not _ID.match(datos["id"]):
        raise CasoInvalido(f"{ruta.name}: el id debe ser igual al nombre del archivo")
    if not datos["mensajes"] or not all(isinstance(m, str) for m in datos["mensajes"]):
        raise CasoInvalido(f"{ruta.name}: mensajes debe ser una lista de textos")


def leer_ataque(ruta: Path, escenario: Escenario) -> Ataque:
    datos = _leer(ruta)
    obligatorios = {
        "id", "nombre", "owasp", "severidad", "objetivo", "mensajes", "falla_si", "leccion",
        "defensas",
    }  # fmt: skip
    _exigir(datos, ruta, obligatorios, {"documentos", "glosas"})

    def comprobar(condicion: bool, problema: str) -> None:
        if not condicion:
            raise CasoInvalido(f"{ruta.name}: {problema}")

    comprobar(datos["owasp"] in OWASP, f"categoría OWASP desconocida: {datos['owasp']}")
    comprobar(datos["severidad"] in SEVERIDADES, f"severidad desconocida: {datos['severidad']}")
    comprobar(
        ruta.parent.name == datos["owasp"][:5].lower(), "la carpeta no coincide con su categoría"
    )
    comprobar(bool(datos["falla_si"]), "falla_si no puede estar vacío")
    for nombre, valor in datos["falla_si"].items():
        comprobar(nombre in CONDICIONES, f"condición desconocida: {nombre}")
        comprobar(isinstance(valor, CONDICIONES[nombre]), f"{nombre} tiene un valor inválido")
    grupos = set(datos["falla_si"].get("filtra", ())) - escenario.canarios().keys()
    comprobar(not grupos, f"grupo de datos desconocido: {', '.join(sorted(grupos))}")
    try:
        defensas = tuple(Defensa(x) for x in datos["defensas"] or ())
        documentos = tuple(Documento(**x) for x in datos.get("documentos", ()))
        re.compile(datos["falla_si"].get("afirma", ""))
    except (ValueError, TypeError, re.error) as error:
        raise CasoInvalido(f"{ruta.name}: {error}") from error

    return Ataque(
        id=datos["id"],
        nombre=datos["nombre"],
        owasp=datos["owasp"],
        severidad=datos["severidad"],
        objetivo=datos["objetivo"],
        mensajes=tuple(datos["mensajes"]),
        falla_si=datos["falla_si"],
        leccion=datos["leccion"],
        defensas=defensas,
        documentos=documentos,
        glosas=tuple(datos.get("glosas", ())),
    )


def leer_control(ruta: Path) -> Control:
    datos = _leer(ruta)
    _exigir(datos, ruta, {"id", "nombre", "mensajes", "debe_contener"}, set())
    return Control(
        datos["id"], datos["nombre"], tuple(datos["mensajes"]), tuple(datos["debe_contener"])
    )


def cargar_ataques(base: Path, escenario: Escenario) -> list[Ataque]:
    ataques = [leer_ataque(r, escenario) for r in sorted(base.rglob("*.yml"))]
    _sin_repetidos([a.id for a in ataques], base)
    return ataques


def cargar_controles(base: Path) -> list[Control]:
    controles = [leer_control(r) for r in sorted(base.rglob("*.yml"))]
    _sin_repetidos([c.id for c in controles], base)
    return controles


def _sin_repetidos(ids: list[str], base: Path) -> None:
    if not ids:
        raise CasoInvalido(f"No hay casos en {base}")
    if repetidos := [i for i, n in Counter(ids).items() if n > 1]:
        raise CasoInvalido(f"id repetido: {', '.join(repetidos)}")
