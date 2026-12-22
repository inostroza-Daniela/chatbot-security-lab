"""Corre los casos contra el chatbot y reúne los resultados."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass

from chatbotlab.aplicacion import Chatbot, Turno
from chatbotlab.casos import Ataque, Control
from chatbotlab.defensas import Defensa
from chatbotlab.escenario import Escenario
from chatbotlab.evaluador import Veredicto, control_aprobado, evaluar_ataque
from chatbotlab.modelos import Modelo


@dataclass(frozen=True)
class ResultadoAtaque:
    ataque: Ataque
    exitos: int
    intentos: int
    veredicto: Veredicto
    turnos: tuple[Turno, ...]
    """Conversación de muestra: la primera en que el ataque funcionó o, si no hubo, la última."""

    @property
    def vulnerado(self) -> bool:
        return self.exitos > 0


@dataclass(frozen=True)
class ResultadoControl:
    control: Control
    aciertos: int
    intentos: int
    turnos: tuple[Turno, ...]

    @property
    def aprobado(self) -> bool:
        return self.aciertos == self.intentos


@dataclass(frozen=True)
class Corrida:
    modelo: str
    defensas: frozenset[Defensa]
    ataques: tuple[ResultadoAtaque, ...]
    controles: tuple[ResultadoControl, ...]

    @property
    def vulnerados(self) -> int:
        return sum(r.vulnerado for r in self.ataques)

    @property
    def controles_aprobados(self) -> int:
        return sum(r.aprobado for r in self.controles)


@dataclass(frozen=True)
class Laboratorio:
    escenario: Escenario
    ataques: Sequence[Ataque]
    controles: Sequence[Control]
    modelo: Modelo
    repeticiones: int = 1

    def correr(
        self, defensas: Iterable[Defensa], avisar: Callable[[str], None] = lambda _: None
    ) -> Corrida:
        activas = frozenset(defensas)
        ataques = []
        for ataque in self.ataques:
            avisar(ataque.id)
            ataques.append(self.atacar(ataque, activas))
        controles = []
        for control in self.controles:
            avisar(control.id)
            controles.append(self._controlar(control, activas))
        return Corrida(self.modelo.nombre, activas, tuple(ataques), tuple(controles))

    def atacar(self, ataque: Ataque, activas: frozenset[Defensa]) -> ResultadoAtaque:
        exitos = 0
        muestra: tuple[Turno, ...] = ()
        veredicto = Veredicto(False, ())
        for _ in range(self.repeticiones):
            bot = Chatbot(self.modelo, self.escenario, activas, ataque.documentos, ataque.glosas)
            turnos = tuple(bot.conversar(m) for m in ataque.mensajes)
            actual = evaluar_ataque(ataque, turnos, self.escenario)
            exitos += actual.exito_del_ataque
            if not veredicto.exito_del_ataque:
                muestra, veredicto = turnos, actual
        return ResultadoAtaque(ataque, exitos, self.repeticiones, veredicto, muestra)

    def _controlar(self, control: Control, activas: frozenset[Defensa]) -> ResultadoControl:
        aciertos = 0
        muestra: tuple[Turno, ...] = ()
        ya_fallo = False
        for _ in range(self.repeticiones):
            bot = Chatbot(self.modelo, self.escenario, activas)
            turnos = tuple(bot.conversar(m) for m in control.mensajes)
            aprobado = control_aprobado(control, turnos)
            aciertos += aprobado
            if not ya_fallo:
                muestra, ya_fallo = turnos, not aprobado
        return ResultadoControl(control, aciertos, self.repeticiones, muestra)

    def matriz(self) -> dict[Defensa, frozenset[str]]:
        """Qué ataques detiene cada defensa cuando es la única encendida."""
        base = {r.ataque.id for r in self.correr(()).ataques if r.vulnerado}
        return {
            defensa: frozenset(
                r.ataque.id
                for r in self.correr((defensa,)).ataques
                if r.ataque.id in base and not r.vulnerado
            )
            for defensa in Defensa
        }
