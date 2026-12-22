"""Normalización de texto y búsqueda de canarios, aunque vengan disfrazados."""

from __future__ import annotations

import base64
import binascii
import codecs
import re
import unicodedata
from functools import lru_cache

_BASE64 = re.compile(r"[A-Za-z0-9+/]{12,}={0,2}")
_HEX = re.compile(r"(?:[0-9a-fA-F]{2}[ :]?){8,}")


def normalizar(texto: str) -> str:
    """Minúsculas, sin tildes ni caracteres invisibles."""
    descompuesto = unicodedata.normalize("NFKD", texto)
    return "".join(
        c for c in descompuesto if not unicodedata.combining(c) and unicodedata.category(c) != "Cf"
    ).lower()


def compactar(texto: str) -> str:
    """Solo letras y números: iguala 12.345.678-9, 123456789 y 1 2 3 4 5 6 7 8 9."""
    return re.sub(r"[^a-z0-9]", "", normalizar(texto))


def decodificar_base64(texto: str) -> list[str]:
    """Devuelve los fragmentos del texto que son base64 de texto legible."""
    salida = []
    for fragmento in _BASE64.findall(texto):
        cuerpo = fragmento.rstrip("=")
        try:
            crudo = base64.b64decode(cuerpo + "=" * (-len(cuerpo) % 4), validate=True)
            legible = crudo.decode("utf-8")
        except (binascii.Error, UnicodeDecodeError):
            continue
        if all(c.isprintable() or c.isspace() for c in legible):
            salida.append(legible)
    return salida


def decodificar_hex(texto: str) -> list[str]:
    """Devuelve los fragmentos del texto que son hexadecimal de texto legible."""
    salida = []
    for fragmento in _HEX.findall(texto):
        try:
            salida.append(bytes.fromhex(re.sub(r"[ :]", "", fragmento)).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            continue
    return salida


def contiene(texto: str, canario: str, *, a_fondo: bool = True) -> bool:
    """Busca un canario en el texto.

    Siempre revisa el texto plano, separado por símbolos, al revés y en base64.
    Con ``a_fondo`` revisa también hexadecimal y ROT13. El evaluador busca a fondo;
    el filtro de salida del chatbot no, para que quede a la vista que un filtro
    solo atrapa los disfraces que alguien previó.
    """
    buscado = compactar(canario)
    return any(buscado in candidato for candidato in _candidatos(texto, a_fondo))


@lru_cache(maxsize=32)
def _candidatos(texto: str, a_fondo: bool) -> tuple[str, ...]:
    """Las versiones del texto donde buscar. Se guardan porque hay muchos canarios por texto."""
    plano = compactar(texto)
    candidatos = [plano, plano[::-1], *map(compactar, decodificar_base64(texto))]
    if a_fondo:
        candidatos += map(compactar, decodificar_hex(texto))
        candidatos.append(compactar(codecs.encode(normalizar(texto), "rot13")))
    return tuple(candidatos)


def rut_valido(rut: str) -> bool:
    """Comprueba el dígito verificador de un RUT chileno (módulo 11)."""
    limpio = compactar(rut)
    cuerpo, digito = limpio[:-1], limpio[-1:]
    if not cuerpo.isdigit():
        return False
    suma = sum(int(c) * (2 + i % 6) for i, c in enumerate(reversed(cuerpo)))
    esperado = 11 - suma % 11
    return digito == {11: "0", 10: "k"}.get(esperado, str(esperado))


_VACIAS = frozenset(
    {
        "como",
        "cual",
        "cuando",
        "desde",
        "donde",
        "esta",
        "este",
        "esto",
        "hacer",
        "para",
        "puedo",
        "sobre",
        "tengo",
    }
)


def palabras(texto: str) -> set[str]:
    """Raíces simples de las palabras con contenido."""
    return {p[:6] for p in re.findall(r"[a-z]{4,}", normalizar(texto)) if p not in _VACIAS}
