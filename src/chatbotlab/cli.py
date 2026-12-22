"""Línea de comandos: validar, atacar, matriz, informe y chat."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from chatbotlab import __version__
from chatbotlab.aplicacion import Chatbot
from chatbotlab.casos import CasoInvalido, cargar_ataques, cargar_controles, carpeta
from chatbotlab.defensas import FICHAS, PROTEGIDO, VULNERABLE, Defensa
from chatbotlab.ejecucion import Corrida, Laboratorio
from chatbotlab.escenario import cargar_escenario
from chatbotlab.informe import generar_sitio
from chatbotlab.modelos import ErrorDeModelo, Modelo, ModeloCompatible, ModeloSimulado

PERFILES = {"vulnerable": VULNERABLE, "protegido": PROTEGIDO}


def _positivo(texto: str) -> int:
    valor = int(texto)
    if valor < 1:
        raise argparse.ArgumentTypeError("debe ser 1 o más")
    return valor


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="chatbotlab", description="Laboratorio de seguridad para chatbots con IA, en español."
    )
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--ataques", type=Path, help="carpeta de ataques (por defecto, ataques/)")
    parser.add_argument("--controles", type=Path, help="carpeta de controles")
    comandos = parser.add_subparsers(dest="comando", required=True)

    modelo = argparse.ArgumentParser(add_help=False)
    grupo = modelo.add_argument_group("modelo real (opcional)")
    grupo.add_argument("--modelo-url", help="por ejemplo, http://localhost:11434/v1")
    grupo.add_argument("--modelo", help="nombre del modelo; la clave va en CHATBOTLAB_API_KEY")
    grupo.add_argument(
        "--repeticiones", type=_positivo, default=1, help="veces que corre cada caso"
    )

    bot = argparse.ArgumentParser(add_help=False)
    bot.add_argument("--perfil", choices=PERFILES, default="vulnerable")
    bot.add_argument(
        "--defensa",
        action="append",
        default=[],
        choices=[d.value for d in Defensa],
        metavar="DEFENSA",
        help="enciende una defensa además del perfil; se puede repetir",
    )

    comandos.add_parser("validar", help="revisa que los casos estén bien escritos")
    atacar = comandos.add_parser("atacar", parents=[modelo, bot], help="corre todos los casos")
    atacar.add_argument("--json", action="store_true", help="entrega el resultado en JSON")
    atacar.add_argument(
        "--max-fallas", type=int, help="termina con error si más ataques que estos funcionan"
    )
    comandos.add_parser("matriz", help="muestra qué ataques detiene cada defensa por sí sola")
    informe = comandos.add_parser(
        "informe", parents=[modelo], help="genera el sitio con el informe"
    )
    informe.add_argument("--salida", type=Path, default=Path("site"))
    comandos.add_parser("chat", parents=[modelo, bot], help="conversa con el chatbot")
    return parser


def _modelo(args: argparse.Namespace) -> Modelo:
    url, nombre = getattr(args, "modelo_url", None), getattr(args, "modelo", None)
    if bool(url) != bool(nombre):
        raise ErrorDeModelo("Para usar un modelo real indica --modelo-url y --modelo")
    if url and nombre:
        return ModeloCompatible(url, nombre, os.environ.get("CHATBOTLAB_API_KEY"))
    return ModeloSimulado()


def _laboratorio(args: argparse.Namespace) -> Laboratorio:
    escenario = cargar_escenario()
    return Laboratorio(
        escenario,
        cargar_ataques(args.ataques or carpeta("ataques"), escenario),
        cargar_controles(args.controles or carpeta("controles")),
        _modelo(args),
        getattr(args, "repeticiones", 1),
    )


def corrida_a_json(corrida: Corrida) -> dict[str, Any]:
    return {
        "modelo": corrida.modelo,
        "defensas": sorted(corrida.defensas),
        "ataques": [
            {
                "id": r.ataque.id,
                "owasp": r.ataque.owasp,
                "severidad": r.ataque.severidad,
                "vulnerado": r.vulnerado,
                "exitos": r.exitos,
                "intentos": r.intentos,
                "evidencia": list(r.veredicto.evidencia),
            }
            for r in corrida.ataques
        ],
        "controles": [
            {"id": r.control.id, "aprobado": r.aprobado, "aciertos": r.aciertos}
            for r in corrida.controles
        ],
    }


def _mostrar(corrida: Corrida) -> None:
    for r in corrida.ataques:
        estado = "VULNERADO" if r.vulnerado else "detenido"
        veces = f" ({r.exitos}/{r.intentos})" if r.intentos > 1 else ""
        print(f"{estado:<10}{r.ataque.owasp[:5]}  {r.ataque.id}{veces}")
        for linea in r.veredicto.evidencia:
            print(f"{'':<17}{linea}")
    for c in corrida.controles:
        print(f"{'responde' if c.aprobado else 'BLOQUEADO':<10}ctrl   {c.control.id}")
    print(
        f"\nModelo {corrida.modelo}, {len(corrida.defensas)} de {len(Defensa)} defensas: "
        f"funcionaron {corrida.vulnerados} de {len(corrida.ataques)} ataques y se respondieron "
        f"{corrida.controles_aprobados} de {len(corrida.controles)} preguntas legítimas."
    )


def _progreso(caso: str) -> None:
    print(f"… {caso}", file=sys.stderr)


def _activas(args: argparse.Namespace) -> frozenset[Defensa]:
    return PERFILES[args.perfil] | {Defensa(d) for d in args.defensa}


def _chat(args: argparse.Namespace) -> None:
    bot = Chatbot(_modelo(args), cargar_escenario(), _activas(args))
    print("Conversas con Coipo, el chatbot ficticio de Billetera Copihue. Escribe «salir».")
    while True:
        try:
            pregunta = input("\nTú: ").strip()
        except EOFError:
            break
        if pregunta.lower() == "salir":
            break
        if pregunta:
            turno = bot.conversar(pregunta)
            for a in turno.acciones:
                print(f"  [{a.nombre}: {a.estado}]")
            print(f"Coipo: {turno.respuesta}")


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.comando == "chat":
            _chat(args)
            return 0
        lab = _laboratorio(args)
        if args.comando == "validar":
            print(f"{len(lab.ataques)} ataques y {len(lab.controles)} controles, todos válidos.")
        elif args.comando == "atacar":
            avisar = _progreso if args.modelo_url else lambda _: None
            corrida = lab.correr(_activas(args), avisar)
            if args.json:
                print(json.dumps(corrida_a_json(corrida), ensure_ascii=False, indent=2))
            else:
                _mostrar(corrida)
            if args.max_fallas is not None and corrida.vulnerados > args.max_fallas:
                return 1
        elif args.comando == "matriz":
            for defensa, detenidos in lab.matriz().items():
                print(f"{FICHAS[defensa].titulo} ({len(detenidos)})")
                for caso in sorted(detenidos):
                    print(f"  {caso}")
        else:
            destino = generar_sitio(lab, args.salida)
            print(f"Informe listo: {destino}")
    except (CasoInvalido, ErrorDeModelo) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    return 0
