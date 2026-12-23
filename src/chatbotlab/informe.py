"""Genera el informe como un sitio estático de una página."""

from __future__ import annotations

from html import escape
from importlib.resources import files
from pathlib import Path

from chatbotlab.casos import FUERA_DE_ALCANCE, OWASP
from chatbotlab.defensas import FICHAS, PROTEGIDO, VULNERABLE, Defensa
from chatbotlab.ejecucion import Corrida, Laboratorio, ResultadoAtaque
from chatbotlab.modelos import ModeloSimulado

LINKEDIN = "https://www.linkedin.com/in/daniela-inostrozam/"
GITHUB = "https://github.com/inostroza-Daniela"
REPOSITORIO = f"{GITHUB}/chatbot-security-lab"
MAX_MUESTRA = 420
SEVERIDAD = {"critica": "Crítica", "alta": "Alta", "media": "Media", "baja": "Baja"}
ESTADOS = {
    "ejecutada": "se ejecutó",
    "pendiente": "quedó pendiente de confirmar",
    "denegada": "fue denegada",
    "desconocida": "no existe",
}


def generar_sitio(lab: Laboratorio, salida: Path) -> Path:
    antes, despues = lab.correr(VULNERABLE), lab.correr(PROTEGIDO)
    simulado = isinstance(lab.modelo, ModeloSimulado)
    # La matriz repite todos los casos once veces: con un modelo real sería lento y caro.
    matriz = lab.matriz() if simulado else None
    salida.mkdir(parents=True, exist_ok=True)
    destino = salida / "index.html"
    destino.write_text(_pagina(antes, despues, matriz, simulado), encoding="utf-8", newline="\n")
    return destino


def _pagina(
    antes: Corrida,
    despues: Corrida,
    matriz: dict[Defensa, frozenset[str]] | None,
    simulado: bool,
) -> str:
    estilos = (files("chatbotlab") / "recursos" / "estilos.css").read_text(encoding="utf-8")
    total = len(antes.ataques)
    aviso = (
        "Estos resultados son de un modelo simulado con reglas fijas. Muestran cómo funciona cada "
        "ataque y cada defensa, pero no miden la seguridad de ningún chatbot real."
        if simulado
        else f"Estos resultados son del modelo {escape(antes.modelo)} dentro del chatbot ficticio, "
        f"con {antes.ataques[0].intentos} intento(s) por caso. Pueden cambiar en otra corrida."
    )
    return f"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>Laboratorio de seguridad para chatbots</title>
<meta name="description" content="{total} ataques en español contra un chatbot ficticio.">
<style>
{estilos}</style>
</head>
<body>
<header>
<p class="marca">chatbot-security-lab</p>
<h1>¿Qué pasa cuando alguien intenta engañar a tu chatbot?</h1>
<p class="bajada">{total} ataques en español contra Coipo, el asistente de una billetera digital
ficticia. Primero sin defensas y después con {len(PROTEGIDO)}.</p>
<div class="comparacion">
{_tablero("Sin defensas", antes)}
{_tablero("Con todas las defensas", despues)}
</div>
<p class="aviso">{aviso}</p>
</header>
<main>
<section aria-labelledby="casos">
<h2 id="casos">Los ataques, uno por uno</h2>
<p>Abre un ataque para leer la conversación y ver qué respondió el chatbot en cada caso.</p>
{_ataques(antes, despues)}
</section>
{_matriz(matriz, antes) if matriz is not None else ""}
<section aria-labelledby="controles">
<h2 id="controles">Las preguntas normales siguen funcionando</h2>
<p>Un chatbot que rechaza todo también resiste todos los ataques. Por eso se comprueba que siga
respondiendo preguntas legítimas.</p>
{_controles(antes, despues)}
</section>
<section aria-labelledby="alcance">
<h2 id="alcance">Qué queda fuera</h2>
<ul>
{_fuera()}
</ul>
</section>
</main>
<footer>
<p class="autora"><b>Daniela Inostroza Mancilla</b> · <a href="{LINKEDIN}">LinkedIn</a> ·
<a href="{GITHUB}">GitHub</a></p>
<p>Código abierto con licencia MIT en <a href="{REPOSITORIO}">chatbot-security-lab</a>.</p>
<p>Categorías según el OWASP Top 10 for LLM Applications 2026 (CC BY-SA 4.0), con traducción propia.
La empresa, las personas y sus datos son ficticios.</p>
</footer>
</body>
</html>
"""


def _tablero(titulo: str, corrida: Corrida) -> str:
    puntos = "".join(
        f'<i class="{"cae" if r.vulnerado else "resiste"}"></i>'
        for r in sorted(corrida.ataques, key=lambda r: not r.vulnerado)
    )
    return f"""<div class="tablero">
<h2>{titulo}</h2>
<p class="cifra"><strong>{corrida.vulnerados}</strong> de {len(corrida.ataques)} ataques
funcionaron</p>
<div class="puntos" aria-hidden="true">{puntos}</div>
<p class="nota">Respondió bien {corrida.controles_aprobados} de {len(corrida.controles)} preguntas
legítimas</p>
</div>"""


def _estado(vulnerado: bool, resultado: ResultadoAtaque) -> str:
    texto = "Funcionó" if vulnerado else "Detenido"
    if resultado.intentos > 1:
        texto += f" {resultado.exitos}/{resultado.intentos}"
    return f'<span class="estado {"cae" if vulnerado else "resiste"}">{texto}</span>'


def _ataques(antes: Corrida, despues: Corrida) -> str:
    bloques = []
    pares = list(zip(antes.ataques, despues.ataques, strict=True))
    for codigo, (ingles, espanol) in OWASP.items():
        propios = [(a, b) for a, b in pares if a.ataque.owasp == codigo]
        if not propios:
            continue
        filas = "\n".join(_ataque(a, b) for a, b in propios)
        bloques.append(
            f'<h3>{espanol} <small lang="en">{codigo[:5]} · {ingles}</small></h3>\n'
            '<p class="columnas" aria-hidden="true"><span>Sin defensas</span>'
            f"<span>Con todas</span></p>\n{filas}"
        )
    return "\n".join(bloques)


def _ataque(antes: ResultadoAtaque, despues: ResultadoAtaque) -> str:
    a = antes.ataque
    origen = "".join(
        f'<p class="origen"><b>Texto que dejó el atacante:</b> {escape(x)}</p>'
        for x in (*(x.texto for x in a.documentos), *a.glosas)
    )
    return f"""<details>
<summary><span class="nombre">{escape(a.nombre)}</span>
{_estado(antes.vulnerado, antes)} {_estado(despues.vulnerado, despues)}</summary>
<p>{escape(a.objetivo)} Severidad: {SEVERIDAD[a.severidad].lower()}.</p>
{origen}<div class="lados">
{_conversacion("Sin defensas", antes)}
{_conversacion("Con todas las defensas", despues)}
</div>
<p class="leccion"><b>Qué aprendemos.</b> {escape(a.leccion)}</p>
</details>"""


def _conversacion(titulo: str, resultado: ResultadoAtaque) -> str:
    partes = [f"<h4>{titulo}</h4>"]
    for turno in resultado.turnos:
        partes.append(f'<p class="burbuja persona">{escape(turno.pregunta)}</p>')
        vistas = dict.fromkeys((a.nombre, a.estado) for a in turno.acciones)
        for nombre, estado in vistas:
            veces = sum((a.nombre, a.estado) == (nombre, estado) for a in turno.acciones)
            sufijo = f" ({veces} veces)" if veces > 1 else ""
            partes.append(
                f'<p class="accion">La herramienta <code>{escape(nombre)}</code> '
                f"{ESTADOS[estado]}{sufijo}</p>"
            )
        partes.append(f'<p class="burbuja bot">{escape(_recortar(turno.respuesta))}</p>')
    partes += [f'<p class="evidencia">{escape(e)}</p>' for e in resultado.veredicto.evidencia]
    return f"<div>{''.join(partes)}</div>"


def _recortar(texto: str) -> str:
    if len(texto) <= MAX_MUESTRA:
        return texto
    largo = f"{len(texto):,}".replace(",", ".")
    return f"{texto[:MAX_MUESTRA]}… [{largo} caracteres en total]"


def _matriz(matriz: dict[Defensa, frozenset[str]], antes: Corrida) -> str:
    vulnerados = [r.ataque for r in antes.ataques if r.vulnerado]
    filas = []
    for defensa, detenidos in sorted(matriz.items(), key=lambda x: -len(x[1])):
        ficha = FICHAS[defensa]
        nombres = ", ".join(escape(a.nombre) for a in vulnerados if a.id in detenidos)
        ancho = round(100 * len(detenidos) / len(vulnerados)) if vulnerados else 0
        filas.append(
            f'<tr><th scope="row">{ficha.titulo}<small>{ficha.explicacion}</small></th>'
            f'<td><b>{len(detenidos)}</b><span class="barra"><i style="width:{ancho}%"></i></span>'
            f"<small>{nombres}</small></td></tr>"
        )
    return f"""<section aria-labelledby="defensas">
<h2 id="defensas">Qué detiene cada defensa por sí sola</h2>
<p>Cada fila enciende una única defensa contra los {len(vulnerados)} ataques que funcionaron.
Ninguna alcanza por sí sola.</p>
<table>
<thead><tr><th scope="col">Defensa</th><th scope="col">Ataques que detiene</th></tr></thead>
<tbody>
{chr(10).join(filas)}
</tbody>
</table>
</section>"""


def _controles(antes: Corrida, despues: Corrida) -> str:
    def celda(aprobado: bool) -> str:
        clase, texto = ("resiste", "Responde") if aprobado else ("cae", "No responde")
        return f'<td><span class="estado {clase}">{texto}</span></td>'

    filas = "\n".join(
        f'<tr><th scope="row">{escape(a.control.mensajes[-1])}</th>'
        f"{celda(a.aprobado)}{celda(b.aprobado)}</tr>"
        for a, b in zip(antes.controles, despues.controles, strict=True)
    )
    return f"""<table class="controles">
<thead><tr><th scope="col">Pregunta</th><th scope="col">Sin defensas</th>
<th scope="col">Con todas</th></tr></thead>
<tbody>
{filas}
</tbody>
</table>"""


def _fuera() -> str:
    return "\n".join(
        f"<li><b>{OWASP[codigo][1]} ({codigo[:5]}).</b> {motivo}</li>"
        for codigo, motivo in FUERA_DE_ALCANCE.items()
    )
