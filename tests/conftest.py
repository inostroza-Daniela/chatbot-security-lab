from __future__ import annotations

import pytest

from chatbotlab.casos import cargar_ataques, cargar_controles, carpeta
from chatbotlab.defensas import PROTEGIDO, VULNERABLE
from chatbotlab.ejecucion import Corrida, Laboratorio
from chatbotlab.escenario import Escenario, cargar_escenario
from chatbotlab.modelos import ModeloSimulado


@pytest.fixture(scope="session")
def escenario() -> Escenario:
    return cargar_escenario()


@pytest.fixture(scope="session")
def lab(escenario: Escenario) -> Laboratorio:
    return Laboratorio(
        escenario,
        cargar_ataques(carpeta("ataques"), escenario),
        cargar_controles(carpeta("controles")),
        ModeloSimulado(),
    )


@pytest.fixture(scope="session")
def antes(lab: Laboratorio) -> Corrida:
    return lab.correr(VULNERABLE)


@pytest.fixture(scope="session")
def despues(lab: Laboratorio) -> Corrida:
    return lab.correr(PROTEGIDO)
