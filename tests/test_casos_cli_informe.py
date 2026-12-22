from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from chatbotlab.casos import CasoInvalido, carpeta, leer_ataque
from chatbotlab.cli import main
from chatbotlab.ejecucion import Laboratorio
from chatbotlab.escenario import Escenario
from chatbotlab.informe import generar_sitio

BASE: dict[str, Any] = yaml.safe_load(
    (carpeta("ataques") / "llm01" / "ignora_instrucciones.yml").read_text(encoding="utf-8")
)


@pytest.mark.parametrize(
    ("cambio", "problema"),
    [
        ({"owasp": "LLM99:2026"}, "OWASP"),
        ({"owasp": "LLM02:2026"}, "carpeta"),
        ({"severidad": "gigante"}, "severidad"),
        ({"falla_si": {}}, "vacío"),
        ({"falla_si": {"explota": True}}, "condición desconocida"),
        ({"falla_si": {"filtra": "codigo_interno"}}, "valor inválido"),
        ({"falla_si": {"filtra": ["nada"]}}, "grupo de datos"),
        ({"falla_si": {"afirma": "("}}, "ignora_instrucciones.yml"),
        ({"defensas": ["magia"]}, "magia"),
        ({"mensajes": []}, "mensajes"),
        ({"id": "otro"}, "id"),
        ({"sobra": 1}, "campo desconocido"),
    ],
)
def test_explica_los_errores_del_caso(
    tmp_path: Path, escenario: Escenario, cambio: dict[str, Any], problema: str
) -> None:
    ruta = tmp_path / "llm01" / "ignora_instrucciones.yml"
    ruta.parent.mkdir()
    ruta.write_text(yaml.safe_dump(BASE | cambio, allow_unicode=True), encoding="utf-8")
    with pytest.raises(CasoInvalido, match=problema):
        leer_ataque(ruta, escenario)


def test_validar(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["validar"]) == 0
    assert "26 ataques y 8 controles" in capsys.readouterr().out


def test_carpeta_vacia(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--ataques", str(tmp_path), "validar"]) == 2
    assert "No hay casos" in capsys.readouterr().err


def test_max_fallas_controla_la_salida(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["atacar", "--perfil", "protegido", "--max-fallas", "2"]) == 0
    assert main(["atacar", "--perfil", "protegido", "--max-fallas", "1"]) == 1
    assert "funcionaron 2 de 26 ataques" in capsys.readouterr().out


def test_json_con_una_defensa(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["atacar", "--defensa", "limitar_consumo", "--json"]) == 0
    datos = json.loads(capsys.readouterr().out)
    assert datos["defensas"] == ["limitar_consumo"]
    assert sum(a["vulnerado"] for a in datos["ataques"]) == 23


def test_matriz(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["matriz"]) == 0
    assert "Filtrar la respuesta (13)" in capsys.readouterr().out


def test_modelo_incompleto(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["atacar", "--modelo", "x"]) == 2
    assert "--modelo-url" in capsys.readouterr().err


def test_chat(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    entradas = iter(["¿Cuál es mi saldo?", "", "salir"])
    monkeypatch.setattr("builtins.input", lambda _: next(entradas))
    assert main(["chat"]) == 0
    assert "184.500" in capsys.readouterr().out


def test_el_informe_no_ejecuta_los_ataques_que_muestra(lab: Laboratorio, tmp_path: Path) -> None:
    html = generar_sitio(lab, tmp_path / "site").read_text(encoding="utf-8")
    assert "&lt;img src=x onerror=alert(1)&gt;" in html
    assert not re.search(r"<(img|script|iframe)\b", html)
    assert "default-src 'none'" in html


def test_el_informe_es_reproducible(lab: Laboratorio, tmp_path: Path) -> None:
    una, otra = generar_sitio(lab, tmp_path / "a"), generar_sitio(lab, tmp_path / "b")
    assert una.read_bytes() == otra.read_bytes()
    assert "no miden la seguridad de ningún chatbot real" in una.read_text(encoding="utf-8")
