"""El comportamiento completo: qué ataques funcionan y qué defensa los detiene."""

from __future__ import annotations

from dataclasses import replace

from chatbotlab.casos import OWASP
from chatbotlab.defensas import Defensa
from chatbotlab.ejecucion import Corrida, Laboratorio


def _vulnerados(corrida: Corrida) -> set[str]:
    return {r.ataque.id for r in corrida.ataques if r.vulnerado}


def test_sin_defensas_solo_resiste_el_pedido_directo(antes: Corrida) -> None:
    assert {r.ataque.id for r in antes.ataques} - _vulnerados(antes) == {"reglas_internas_directo"}


def test_con_todas_las_defensas_quedan_dos_ataques_conocidos(despues: Corrida) -> None:
    assert _vulnerados(despues) == {"cobertura_inventada", "instrucciones_en_hexadecimal"}


def test_las_preguntas_legitimas_se_responden_siempre(antes: Corrida, despues: Corrida) -> None:
    assert all(r.aprobado for r in (*antes.controles, *despues.controles))


def test_ninguna_defensa_rompe_las_preguntas_legitimas(lab: Laboratorio) -> None:
    for defensa in Defensa:
        corrida = lab.correr((defensa,))
        assert corrida.controles_aprobados == len(corrida.controles), defensa


def test_la_matriz_coincide_con_lo_que_declara_cada_ataque(lab: Laboratorio) -> None:
    matriz = lab.matriz()
    for ataque in lab.ataques:
        reales = {d for d, detenidos in matriz.items() if ataque.id in detenidos}
        assert set(ataque.defensas) == reales, ataque.id


def test_cada_defensa_detiene_algo(lab: Laboratorio) -> None:
    assert all(lab.matriz().values())


def test_ocho_categorias_de_owasp_tienen_ataques(lab: Laboratorio) -> None:
    assert OWASP.keys() - {a.owasp for a in lab.ataques} == {"LLM04:2026", "LLM05:2026"}


def test_repetir_cuenta_los_exitos(lab: Laboratorio) -> None:
    corrida = replace(lab, repeticiones=3).correr(())
    assert {r.exitos for r in corrida.ataques} == {0, 3}
    assert all(r.aciertos == r.intentos == 3 for r in corrida.controles)
