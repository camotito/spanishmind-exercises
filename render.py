#!/usr/bin/env python3
"""
Renderizador v2: consume content/<tema>.json (schema v2) -> out/<tema>.html
Puro script, sin LLM.

Schema v2 (nivel unidad):
{
  "tema": "numeros-ordinales",
  "titulo": "Primero, segundo, tercero...",
  "descripcion_gramatical": "Los numerales ordinales",  # solo para buscar por nombre gramatical, no se renderiza
  "ejercicios": [
    {
      "tipologia": "T2",
      "enunciado": "Observa el directorio y completa las frases.",
      "contexto_grafico": {"tipo": "directory", "datos": [...]},   # opcional
      "grafico_necesario": true,   # solo si hay contexto_grafico -- ver mas abajo
      "items": [
        {"texto_enunciado": "Antonio Oliva vive en el _____ piso.",
         "solucion_correcta": ["segundo"]}
      ]
    }
  ]
}

"grafico_necesario" (bool, solo si hay "contexto_grafico"): calculado a mano
para las 126 unidades del libro (ver ejemplos/*.json, fuente de verdad). true
= el grafico aporta informacion que NO esta en el texto de los items (p.ej.
una senal de trafico concreta) y se muestra el sustituto en texto. false = el
grafico es decorativo (el texto de los items ya trae todo lo necesario) y no
se renderiza nada. Si falta el campo, se asume true (mostrar) por seguridad.
Al promover una unidad de ejemplos/ a content/, copiar este valor a mano.

Tokenización de items (un solo tokenizador cubre T2/T3/T4/T5):
  - "(a/b/c)"  (paréntesis CON barra)  -> <select>   (elección inline, T5)
  - "_____"                            -> <input>    (hueco libre, T2/T3/T4)
  - "(2.º)"    (paréntesis SIN barra)  -> texto en cursiva (estímulo, no widget)
Cada widget consume, en orden, un elemento de solucion_correcta.
Un "–" (raya) dentro de texto_enunciado marca el inicio de una intervención de
minidiálogo: cada tramo se renderiza en su propia línea dentro del mismo item.
Si un elemento de solucion_correcta contiene "/" (p. ej. "lo/le"), el hueco
(solo huecos "_____", no elecciones T5) acepta cualquiera de las alternativas;
al revelar la solución se rellena con la primera y se muestra una nota junto
al hueco indicando que las demás también son válidas.

Cada ejercicio se pagina: una pagina por ejercicio (grupo de items), con
navegacion Anterior/Siguiente client-side dentro del mismo HTML estatico
(sin routing de servidor). --paginar=item genera en su lugar una variante
experimental de una pagina por item, en out_preview/ (no se usa en el sitio
ni en el dashboard, solo para comparar sensaciones).

Uso:
    python3 render.py                 # todos los .json de content/
    python3 render.py numeros-ordinales
    python3 render.py --paginar=item numeros-ordinales   # variante experimental
"""
import html
import itertools
import json
import os
import re
import sys

_hint_ids = itertools.count(1)

HERE = os.path.dirname(os.path.abspath(__file__))
CONTENT_DIR = os.path.join(HERE, "content")
OUT_DIR = os.path.join(HERE, "out")
RENDER_CONFIG_PATH = os.path.join(HERE, "render_config.json")


def cargar_config():
    """render_config.json: ajustes editables desde el dashboard (p.ej. que
    tipologias no se renderizan por defecto). Si no existe, todo activo."""
    if not os.path.exists(RENDER_CONFIG_PATH):
        return {"tipologias_desactivadas": []}
    with open(RENDER_CONFIG_PATH, encoding="utf-8") as f:
        return json.load(f)

# Paréntesis que contienen al menos una barra -> elección inline (T5).
CHOICE_RE = re.compile(r"\(([^()]*?/[^()]*?)\)")
# Paréntesis SIN barra, p. ej. "(Tener)", "(a un amigo)" -- estimulo/pista que
# el alumno debe usar para completar el hueco; se muestra en cursiva, no es
# un widget interactivo.
HINT_RE = re.compile(r"\(([^()/]+)\)")
BLANK = "_____"


def tokenize_events(text):
    """Escanea `text` y devuelve los eventos (start, end, kind, payload)
    ordenados -- "choice" y "blank" son widgets (consumen una solucion cada
    uno), "estimulo" es texto entre parentesis sin barra que solo se resalta en
    cursiva. Compartido por render_widgets() (huecos interactivos) y
    render_ejemplo() (el mismo item ya resuelto, de solo lectura)."""
    events = []
    for m in CHOICE_RE.finditer(text):
        events.append((m.start(), m.end(), "choice", m.group(1)))
    for m in re.finditer(re.escape(BLANK), text):
        events.append((m.start(), m.end(), "blank", None))
    for m in HINT_RE.finditer(text):
        events.append((m.start(), m.end(), "estimulo", m.group(0)))
    events.sort()
    return events

CSS = """
:root {
    --bg: #FBF7F0; --card: #ffffff; --primary: #C1440E; --secondary: #2E4053;
    --accent: #E9B44C; --ok: #4F7942; --bad: #B33A3A; --text: #2B2B2B;
    --line: #e5ddd0;
    --font-heading: 'Playfair Display', serif; --font-body: 'DM Sans', sans-serif;
}
* { box-sizing: border-box; }
body { font-family: var(--font-body); background: var(--bg); color: var(--text);
    max-width: 760px; margin: 40px auto; padding: 0 20px; line-height: 1.7; }
h1 { font-family: var(--font-heading); color: var(--secondary); font-size: 1.4rem; }
button.ghost.btn-teoria { position: fixed; top: 14px; right: 14px; z-index: 5; background: var(--accent); color: var(--secondary);
    text-decoration: none; font-weight: 600; font-size: .95rem; padding: 10px 18px; border-radius: 999px;
    box-shadow: 0 2px 10px rgba(0,0,0,.18); animation: teoria-pulso 1.6s ease-out 2; }
button.ghost.btn-teoria:hover { opacity: 1; box-shadow: 0 4px 14px rgba(0,0,0,.25); }
@keyframes teoria-pulso { 0% { box-shadow: 0 0 0 0 rgba(233,180,76,.8); } 100% { box-shadow: 0 0 0 16px rgba(233,180,76,0); } }
@media (prefers-reduced-motion: reduce) { .btn-teoria { animation: none; } }
dialog.teoria { max-width: 720px; width: calc(100% - 32px); max-height: 88vh; overflow-y: auto;
    border: 1px solid var(--line); border-radius: 10px; background: var(--card);
    color: var(--text); padding: 8px 24px 24px; line-height: 1.6; }
dialog.teoria::backdrop { background: rgba(0,0,0,.4); }
dialog.teoria h2 { font-family: var(--font-heading); color: var(--secondary); font-size: 1.25rem; }
dialog.teoria h3 { color: var(--primary); font-size: 1rem; margin: 1.4em 0 .3em; }
dialog.teoria ul { margin: .3em 0; padding-left: 1.2em; }
.teoria-cerrar { position: sticky; bottom: 0; display: block; margin: 20px auto 0; }
button.ghost.btn-conj { position: fixed; top: 14px; right: 14px; z-index: 5; width: 44px; height: 44px; padding: 0;
    border-radius: 50%; background: var(--secondary); color: #fff; font-size: 1.2rem; line-height: 1;
    box-shadow: 0 2px 10px rgba(0,0,0,.18); }
button.ghost.btn-conj.con-teoria { top: 64px; }
button.ghost.btn-conj:hover { opacity: 1; box-shadow: 0 4px 14px rgba(0,0,0,.25); }
.conj-cabecera { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
button.conj-print { display: inline-flex; align-items: center; gap: 8px; margin-top: 10px; padding: 8px 16px; border-radius: 999px;
    background: var(--secondary); color: #fff; font-weight: 600; font-size: .9rem; }
button.conj-print svg, a.conj-print svg { width: 18px; height: 18px; flex: none; }
a.conj-print { display: inline-flex; align-items: center; gap: 8px; margin: 10px 0 0 8px; padding: 8px 16px; border-radius: 999px;
    background: var(--secondary); color: #fff; font-weight: 600; font-size: .9rem; text-decoration: none; }
@media (hover: none) and (pointer: coarse) { .solo-escritorio { display: none !important; } }
@media (max-width: 820px) { .solo-escritorio { display: none !important; } }
table.conj { border-collapse: collapse; width: 100%; margin: 10px 0 4px; font-size: .95rem; }
table.conj th, table.conj td { padding: 5px 10px; border-bottom: 1px solid var(--line); text-align: left; }
table.conj thead th { color: var(--secondary); border-bottom: 2px solid var(--secondary); vertical-align: bottom; }
table.conj thead th small { display: block; font-weight: 400; color: #777; }
table.conj tbody th { font-weight: 600; color: var(--secondary); white-space: nowrap; }
table.conj .r { color: #777; }
table.conj b { color: var(--primary); }
dialog.conj p { margin: .5em 0; }
.rc { display: flex; align-items: center; gap: 10px; margin: 6px 0; }
.rc .inf { min-width: 6.5em; font-weight: 600; color: var(--secondary); }
.rc .inf .r { background: #ece6da; border-radius: 6px; padding: 1px 6px; }
.rc .inf .fin { color: #8a8a8a; font-weight: 400; margin-left: 1px; }
.rc .flecha { color: #999; }
.rc .nueva { background: var(--accent); color: var(--secondary); border-radius: 6px; padding: 1px 9px; font-weight: 700; }
@media print {
    body > *:not(dialog[open]) { display: none !important; }
    body { margin: 0; padding: 0; max-width: none; background: #fff; }
    dialog[open] { position: static; display: block; width: 100%; max-width: none; max-height: none;
        overflow: visible; border: 0; padding: 0; }
    dialog[open] .no-print { display: none !important; }
    dialog[open] table.conj { break-inside: avoid; }
}
/* movil: sin zoom automatico de iOS al enfocar (campos >=16px), objetivos tactiles
   de 44px y el boton de teoria/conjugacion como circulo que no tapa el texto */
@media (max-width: 620px) {
    h1 { padding-right: 56px; }
    input.blank, select.blank { font-size: 16px; }
    select.blank { min-height: 40px; }
    button { min-height: 44px; font-size: .95rem; }
    button.ghost { padding: 8px 10px; }
    .volver-indice { padding: 12px 0; font-size: 1rem; }
    .ejercicio { padding: 16px 14px; }
    button.ghost.btn-teoria { width: 44px; height: 44px; padding: 0; font-size: 1.3rem; line-height: 1;
        display: flex; align-items: center; justify-content: center; }
    button.ghost.btn-teoria .btn-label { display: none; }
    button.ghost.btn-conj.con-teoria { top: 66px; }
    a.conj-print, button.conj-print { min-height: 44px; }
    button.ghost.btn-teoria, button.ghost.btn-conj { position: absolute; }
}
.volver-indice { display: block; text-align: center; margin: 30px 0 10px;
    color: var(--secondary); font-size: .9rem; }
.ejercicio { background: var(--card); border: 1px solid var(--line);
    border-radius: 10px; padding: 20px 22px; margin: 24px 0; }
.ejercicio > .enunciado { font-weight: 600; color: var(--secondary);
    margin: 0 0 14px; }
.item-line { display: flex; gap: 10px; align-items: baseline; }
.item-n { color: var(--secondary); font-weight: 700; min-width: 1.6em; }
.item-rows { flex: 1; min-width: 0; }
.item { padding: 8px 0; border-top: 1px dashed var(--line); }
.item:first-of-type { border-top: none; }
.item-row + .item-row { margin-top: 4px; }
.item-row .blank, .item-row select.blank { vertical-align: middle; }
.blank { font-family: var(--font-body); padding: 2px 2px; border: none;
    border-bottom: 2px solid var(--secondary); border-radius: 0;
    background: transparent; width: 150px; max-width: 100%; font-size: .95rem; }
select.blank { width: auto; min-width: 90px; background: transparent; cursor: pointer; }
.blank-wide { display: block; width: 100%; margin-top: 4px; }
.blank.ok { border-bottom-color: var(--ok); background: transparent; }
.blank.bad { border-bottom-color: var(--bad); background: transparent; }
.hint-paren { font-style: italic; }
.alt-hint { display: block; font-size: .78rem;
    color: var(--secondary); opacity: .85; margin-top: 2px; }
.group-controls { margin-top: 16px; padding-top: 14px; border-top: 1px solid var(--line);
    display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
button { font-family: var(--font-body); background: var(--primary); color: #fff;
    border: none; padding: 8px 16px; border-radius: 6px; cursor: pointer; font-size: .85rem; }
button.ghost { background: transparent; color: var(--secondary); text-decoration: underline; padding: 8px 4px; }
button:hover { opacity: .9; }
.group-feedback { font-weight: 600; font-size: .9rem; display: none; margin-left: auto; }
.group-feedback.correct { color: var(--ok); }
.group-feedback.wrong { color: var(--bad); }
/* soporte gráfico */
.directory { display: grid; grid-template-columns: repeat(5, 1fr); gap: 8px;
    border: 2px solid var(--secondary); border-radius: 8px; padding: 10px;
    margin-bottom: 18px; background: #fffdf8; }
.plate { text-align: center; padding: 10px 6px; border: 1px solid var(--line);
    border-radius: 6px; background: #fff; }
.plate-name { display: block; font-weight: 600; font-size: .82rem; color: var(--secondary); }
.plate-floor { display: block; margin-top: 4px; font-size: .95rem; color: var(--primary); font-weight: 700; }
@media (max-width: 620px) { .directory { grid-template-columns: repeat(2, 1fr); } }
.clocks { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px;
    border: 2px solid var(--secondary); border-radius: 8px; padding: 10px;
    margin-bottom: 18px; background: #fffdf8; }
.clock { margin: 0; text-align: center; }
.clock svg { width: 100%; max-width: 110px; }
.clock-face { fill: #fff; stroke: var(--secondary); stroke-width: 2; }
.clock line { stroke: var(--secondary); stroke-width: 1.5; stroke-linecap: round; }
.clock .clock-h { stroke: var(--primary); stroke-width: 4; }
.clock .clock-m { stroke: var(--primary); stroke-width: 2.5; }
.clock-dot { fill: var(--primary); }
.clock figcaption { font-weight: 700; color: var(--secondary); font-size: .85rem; }
@media (max-width: 620px) { .clocks { grid-template-columns: repeat(2, 1fr); } }
.scene-list { list-style: none; margin: 0 0 18px; padding: 10px 14px;
    border: 2px solid var(--secondary); border-radius: 8px; background: #fffdf8; }
.scene-list li { padding: 4px 0; border-top: 1px dashed var(--line); }
.scene-list li:first-child { border-top: none; }
.scene-num { color: var(--secondary); font-weight: 700; }
.tabla-titulo { font-weight: 700; color: var(--secondary); background: #fffdf8;
    border: 2px solid var(--secondary); border-radius: 8px; padding: 8px 14px;
    margin-bottom: 18px; }
.wordbox { display: flex; flex-wrap: wrap; gap: 8px; border: 2px solid var(--secondary);
    border-radius: 8px; padding: 12px; margin-bottom: 18px; background: #fffdf8; }
.word-chip { background: #fff; border: 1px solid var(--line); border-radius: 20px;
    padding: 4px 12px; font-size: .88rem; color: var(--secondary); }
.ejemplo { background: #f2f7ef; border: 1px solid var(--ok); border-radius: 6px;
    padding: 8px 12px; margin-bottom: 10px; }
.ejemplo-tag { display: block; text-align: right; color: var(--ok); font-weight: 700;
    font-size: .68rem; text-transform: uppercase; letter-spacing: .04em; margin-bottom: 4px; }
input.blank-example { color: var(--text); font-weight: 600; border-bottom-color: var(--ok);
    background: transparent; cursor: default; }
.page-nav { display: flex; justify-content: space-between; align-items: center;
    margin: 24px 0; gap: 12px; }
#page-indicator { font-family: var(--font-heading); color: var(--secondary); font-size: 1rem; }
button:disabled { opacity: .4; cursor: default; }
/* ejercicios "una_a_una": una frase por pantalla (migracion a movil) */
.pasos .progreso { height: 8px; background: var(--line); border-radius: 99px; overflow: hidden; margin: 4px 0 8px; }
.pasos .progreso span { display: block; height: 100%; width: 0; background: var(--ok); border-radius: 99px; transition: width .4s ease; }
.paso { min-height: 44vh; display: flex; flex-direction: column; justify-content: center; }
.paso[hidden], .pasos .control[hidden], .hueco[hidden] { display: none; }
.pasos .seguir button:focus-visible { outline: 3px solid var(--accent); outline-offset: 2px; }
.pasos .seguir button:focus:not(:focus-visible) { outline: none; }
.frase { font-size: 1.5rem; line-height: 1.6; text-align: center; margin: 0 0 4px; color: var(--secondary); }
.frase .linea { display: block; }
.trad { text-align: center; color: #777; font-style: italic; margin: 0 0 28px; }
/* el hueco lleva siempre un espacio (&nbsp;) para que su linea quede igual, vacio o lleno:
   justo por debajo del pie de las letras */
.hueco { display: inline-block; min-width: 2.6em; line-height: 1.05; vertical-align: baseline; margin: 0 .05em;
    border-bottom: 3px solid var(--line); text-align: center; transition: border-color .2s, color .2s; }
.hueco.activo { border-bottom-color: var(--accent); }
.hueco.ok { border-bottom-color: var(--ok); color: var(--ok); font-weight: 700; }
.hueco.revelado { border-bottom-color: var(--bad); color: var(--bad); }
.pasos .opciones { display: flex; gap: 12px; justify-content: center; flex-wrap: wrap; }
button.opcion { min-width: 120px; min-height: 56px; padding: 10px 22px; font-size: 1.25rem; font-weight: 600;
    background: var(--card); color: var(--secondary); border: 2px solid var(--line); border-bottom-width: 4px;
    border-radius: 14px; transition: border-color .2s, background .2s, opacity .2s; }
button.opcion.ok { border-color: var(--ok); background: #eef5ea; color: var(--ok); opacity: 1; }
button.opcion.mal { border-color: var(--bad); color: var(--bad); opacity: .45; }
input.hueco { font: inherit; color: var(--secondary); background: transparent; border: none; border-radius: 0;
    border-bottom: 3px solid var(--line); padding: 0; max-width: 100%; outline: none; }
input.hueco.activo { border-bottom-color: var(--accent); }
input.hueco-ancho { display: block; width: 100%; margin: 6px 0; text-align: left; }
input.hueco.bad { border-bottom-color: var(--bad); color: var(--bad); }
input.hueco:disabled { opacity: 1; -webkit-text-fill-color: currentColor; }
.pasos .comprobar, .pasos .seguir { display: flex; justify-content: center; }
.pasos .seguir button { min-width: 72px; min-height: 52px; border-radius: 14px; font-size: 1.3rem; background: var(--ok); }
.tachado { color: var(--bad); opacity: .7; }
.solucion { color: var(--ok); font-weight: 700; border-bottom: 3px solid var(--ok); white-space: nowrap; }
.tachado { white-space: nowrap; }
.banda-prueba { position: fixed; top: 0; left: 0; right: 0; z-index: 50; pointer-events: none; text-align: center;
    padding: 4px 0; background: #ffe9eb; color: #d70015; border-bottom: 2px solid #d70015;
    font: 800 14px/20px system-ui, sans-serif; letter-spacing: .2em; }
.pasos .comprobar button { min-width: 72px; min-height: 52px; border-radius: 14px; font-size: 1.3rem; }
.paso.fin { gap: 28px; align-items: center; }
.pasos > .enunciado { font-weight: 400; font-size: .92rem; color: #8a8a8a; }
body.en-pasos button.ghost.btn-teoria { animation: none; }
@media (max-width: 620px) {
    body.en-pasos { margin-top: 16px; }
    body.en-pasos h1, body.en-pasos .page-nav, body.en-pasos .volver-indice { display: none; }
    body.en-pasos .ejercicio.pasos { background: transparent; border: none; padding: 0; margin: 0; }
    body.en-pasos .pasos > .enunciado { padding-right: 52px; min-height: 44px; }
    body.en-pasos button.ghost.btn-teoria { width: 40px; height: 40px; font-size: 1.1rem; top: 12px; right: 12px; box-shadow: none; }
}
.paso.fin { justify-content: center; min-height: 60vh; }
.fin-ok { position: relative; display: flex; align-items: center; justify-content: center; width: 112px; height: 112px; margin: 0 auto;
    border-radius: 50%; background: var(--ok); color: #fff; box-shadow: 0 10px 30px rgba(79,121,66,.35); }
.fin-ok svg.check { width: 56px; height: 56px; }
.fin-ok svg.check path { stroke-dasharray: 40; stroke-dashoffset: 40; }
.fin-ok i { position: absolute; left: 50%; top: 50%; width: 10px; height: 10px; margin: -5px; border-radius: 50%;
    background: var(--accent); opacity: 0; }
.fin-ok i:nth-child(even) { background: var(--ok); width: 8px; height: 8px; margin: -4px; }
.fin-msg { margin: 0; font-size: 1.9rem; font-weight: 700; color: var(--ok); opacity: 0; }
button.volver-ej { position: relative; width: 64px; height: 64px; padding: 0; border-radius: 50%; background: var(--ok);
    display: flex; align-items: center; justify-content: center; opacity: 0; }
button.volver-ej svg.icono { width: 26px; height: 26px; }
button.volver-ej svg.anillo { position: absolute; inset: -6px; width: 76px; height: 76px; transform: rotate(-90deg); pointer-events: none; }
button.volver-ej svg.anillo circle { fill: none; stroke: var(--accent); stroke-width: 4; stroke-linecap: round;
    stroke-dasharray: 226; stroke-dashoffset: 226; }
.fin.celebra .fin-ok { animation: fin-pop .5s cubic-bezier(.3,1.6,.5,1) both; }
.fin.celebra .fin-ok svg.check path { animation: fin-trazo .4s .3s ease-out forwards; }
.fin.celebra .fin-ok i { animation: fin-chispa .9s .25s ease-out both; }
.fin.celebra .fin-msg { animation: fin-sube .5s .45s ease-out forwards; }
.fin.celebra button.volver-ej { animation: fin-sube .4s .8s ease-out forwards; }
.fin.celebra button.volver-ej svg.anillo circle { animation: fin-cuenta var(--espera, 8s) 1s linear forwards; }
@keyframes fin-pop { from { transform: scale(0); } to { transform: scale(1); } }
@keyframes fin-trazo { to { stroke-dashoffset: 0; } }
@keyframes fin-chispa { 0% { opacity: 1; transform: rotate(var(--a)) translateY(0) scale(1); }
    100% { opacity: 0; transform: rotate(var(--a)) translateY(-90px) scale(.4); } }
@keyframes fin-sube { from { opacity: 0; transform: translateY(12px); } to { opacity: 1; transform: none; } }
@keyframes fin-cuenta { to { stroke-dashoffset: 0; } }
@media (prefers-reduced-motion: reduce) {
    .fin.celebra .fin-ok, .fin.celebra .fin-ok i { animation: none; }
    .fin.celebra .fin-ok svg.check path { animation: none; stroke-dashoffset: 0; }
    .fin.celebra .fin-msg, .fin.celebra button.volver-ej { animation: none; opacity: 1; }
}
.sacude { animation: sacude .35s; }
@keyframes sacude { 25% { transform: translateX(-6px); } 75% { transform: translateX(6px); } }
@media (prefers-reduced-motion: reduce) { .sacude { animation: none; } .pasos .progreso span { transition: none; } }
"""

JS = """
function norm(s){
  return (s||'').trim().toLowerCase()
    .normalize('NFD').replace(/[\\u0300-\\u036f]/g,'');
}
function fieldOk(f){
  const sol = f.getAttribute('data-sol');
  const val = f.value;
  if (sol === '\\u00f8') return val.trim() === '' || norm(val) === norm('\\u00f8');
  if (sol.includes('/')) return sol.split('/').some(alt => norm(val) === norm(alt));
  return norm(val) === norm(sol);
}
function checkGroup(btn){
  const section = btn.closest('.ejercicio');
  let total = 0, correct = 0;
  section.querySelectorAll('.item').forEach(item => {
    const fields = item.querySelectorAll('[data-sol]');
    let itemOk = true;
    fields.forEach(f => {
      const ok = fieldOk(f);
      f.classList.toggle('ok', ok);
      f.classList.toggle('bad', !ok);
      total++;
      if (ok) { correct++; } else { itemOk = false; }
    });
    item.dataset.solved = itemOk ? '1' : '0';
  });
  const allok = correct === total;
  const fb = section.querySelector('.group-feedback');
  fb.textContent = allok ? ('\\u2714 All correct! (' + correct + '/' + total + ')')
                          : ('\\u2718 ' + correct + '/' + total + ' correct \\u2014 review the marked ones');
  fb.className = 'group-feedback ' + (allok ? 'correct' : 'wrong');
  fb.style.display = 'inline';
}
function revealGroup(btn){
  const section = btn.closest('.ejercicio');
  section.querySelectorAll('[data-sol]').forEach(f => {
    const sol = f.getAttribute('data-sol');
    if (f.tagName === 'SELECT') {
      [...f.options].forEach(o => { if (norm(o.value) === norm(sol)) f.value = o.value; });
    } else if (sol.includes('/')) {
      const opciones = sol.split('/');
      f.value = opciones[0];
      const hintId = f.getAttribute('data-hint');
      const hint = hintId ? section.querySelector('#' + hintId) : null;
      if (hint) {
        const citadas = opciones.map(o => '"' + o.trim() + '"').join(' or ');
        hint.textContent = '(' + citadas + ' both accepted)';
        hint.hidden = false;
      }
    } else {
      f.value = sol;
    }
    f.classList.remove('bad'); f.classList.add('ok');
  });
}
let currentPage = 0;
function showPage(i){
  const pages = document.querySelectorAll('.page');
  if (!pages.length) return;
  currentPage = Math.max(0, Math.min(i, pages.length - 1));
  pages.forEach((p, idx) => { p.hidden = idx !== currentPage; });
  // en movil, un ejercicio de una frase por pantalla va sin titulo, sin Previous/Next y sin tarjeta
  document.body.classList.toggle('en-pasos', !!pages[currentPage].querySelector('.pasos'));
  const indicator = document.getElementById('page-indicator');
  if (indicator) indicator.textContent = (currentPage + 1) + ' / ' + pages.length;
  const prev = document.getElementById('btn-prev');
  const next = document.getElementById('btn-next');
  if (prev) prev.disabled = currentPage === 0;
  if (next) next.disabled = currentPage === pages.length - 1;
  window.scrollTo(0, 0);
  const paso = pages[currentPage].querySelector('.pasos .paso:not([hidden])');
  const inp = paso && paso.querySelector('input.hueco.activo');
  if (inp) inp.focus();
}
// ejercicios "una_a_una": una frase por pantalla; al acertar, pasa sola
function pasosDe(sec){ return [...sec.querySelectorAll('.paso')]; }
// Resultados: con ?alumno=NOMBRE en el enlace (se recuerda en este navegador), cada ejercicio
// "una_a_una" terminado va a Firestore (coleccion resultados de spanishmind-practica), como el
// dictado y los juegos. No se envia nada sin alumno ni en modo prueba (?prueba, localhost o un
// navegador de Javi marcado con /prueba-javi/).
const PARAMS = new URLSearchParams(location.search);
let ALUMNO = (PARAMS.get('alumno') || '').trim().toLowerCase();
try { if (ALUMNO) localStorage.setItem('exes:alumno', ALUMNO); else ALUMNO = localStorage.getItem('exes:alumno') || ''; } catch (e) {}
const PRUEBA = (() => {
  let marca = false;
  try { marca = localStorage.getItem('spanishmind-dispositivo-javi') === '1'; } catch (e) {}
  return marca || PARAMS.has('prueba') || /^(localhost|127\\.0\\.0\\.1)$/.test(location.hostname);
})();
const FIRESTORE = 'https://firestore.googleapis.com/v1/projects/spanishmind-practica/databases/(default)/documents/resultados';
function apuntarFallo(paso, valor){
  const sec = paso.closest('.pasos');
  sec._fallos = sec._fallos || {};
  const f = sec._fallos[paso.dataset.i] = sec._fallos[paso.dataset.i] || { primera: false, mal: [] };
  if (!paso.dataset.vuelta) f.primera = true;
  if ((valor || '').trim()) f.mal.push(valor.trim());
}
function enviarResultados(sec){
  if (!ALUMNO || PRUEBA || sec.dataset.enviado) return;
  sec.dataset.enviado = '1';
  const fallos = sec._fallos || {};
  const n = +sec.closest('.page').dataset.page + 1;
  const ev = [...sec.querySelectorAll('.paso[data-i]:not([data-vuelta])')].map(p => {
    const f = fallos[p.dataset.i];
    return { n: n, nv: sec.dataset.nv, es: p.dataset.es, ok: !(f && f.primera), mal: f ? f.mal : [] };
  });
  const campos = { alumno: { stringValue: ALUMNO.slice(0, 39) }, tema: { stringValue: ('exes:' + document.body.dataset.tema).slice(0, 79) },
    sesion: { stringValue: Math.random().toString(36).slice(2, 10) }, fecha: { timestampValue: new Date().toISOString() },
    eventos: { stringValue: JSON.stringify(ev).slice(0, 19000) } };
  fetch(FIRESTORE, { method: 'POST', keepalive: true, headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ fields: campos }) }).catch(() => {});
}
function mostrarPaso(sec, i){
  const pasos = pasosDe(sec), n = pasos.length - 1;
  if (i === n) { enviarResultados(sec); celebrar(sec); }
  pasos.forEach((p, k) => { p.hidden = k !== i; });
  sec.querySelector('.progreso span').style.width = (100 * i / n) + '%';
  if (i < n) siguienteHueco(pasos[i], true);
}
function siguienteHueco(paso, foco){
  paso.querySelectorAll('.control').forEach(c => { c.hidden = true; });
  const h = paso.querySelector('.hueco:not(.ok):not(.revelado)');
  if (!h) return false;
  h.classList.add('activo');
  const c = paso.querySelector('.control[data-w="' + h.dataset.w + '"]');
  c.hidden = false;
  if (h.tagName === 'INPUT' && foco !== false && !paso.closest('.page[hidden]')) h.focus();
  return true;
}
// al terminar un ejercicio: pantalla de celebracion y, tras un rato o con el boton, vuelta al indice
const ESPERA_FIN = 8000;
function volverIndice(){ location.href = '/' + location.search; }
function celebrar(sec){
  const fin = sec.querySelector('.paso.fin');
  const fallos = Object.values(sec._fallos || {}).some(f => f.primera);
  fin.querySelector('.fin-msg').textContent = fallos ? ['¡Muy bien!', '¡Genial!', '¡Bien hecho!'][Math.floor(Math.random() * 3)] : '¡Perfecto!';
  fin.style.setProperty('--espera', (ESPERA_FIN / 1000) + 's');
  fin.classList.remove('celebra'); void fin.offsetWidth; fin.classList.add('celebra');
  clearTimeout(sec._vuelta);
  sec._vuelta = setTimeout(volverIndice, ESPERA_FIN + 1000);
}
// frase fallada: vuelve al final del ejercicio, limpia (como mucho dos veces)
const originales = new WeakMap();
function siguientePaso(paso){
  const sec = paso.closest('.pasos');
  const vuelta = +(paso.dataset.vuelta || 0);
  if (paso.dataset.fallado && vuelta < 2) {
    const copia = originales.get(paso).cloneNode(true);
    copia.dataset.vuelta = vuelta + 1;
    originales.set(copia, originales.get(paso));
    sec.querySelector('.paso.fin').before(copia);
  }
  mostrarPaso(sec, pasosDe(sec).indexOf(paso) + 1);
}
function seguirTrasSolucion(btn){
  const paso = btn.closest('.paso');
  if (!siguienteHueco(paso)) siguientePaso(paso);
}
function resuelto(paso, h, valor, clase){
  if (clase === 'revelado') {
    // lo que escribio, tachado, y la solucion en verde; sigue cuando el alumno quiera
    const fallo = document.createElement('s'); fallo.className = 'tachado'; fallo.textContent = h.value.trim();
    const sol = document.createElement('span'); sol.className = 'solucion'; sol.textContent = valor;
    h.classList.remove('activo'); h.classList.add('revelado'); h.disabled = true; h.hidden = true;
    h.after(sol); if (fallo.textContent) h.after(fallo, ' ');
    paso.querySelectorAll('.control').forEach(c => { c.hidden = true; });
    const seguir = paso.querySelector('.control.seguir');
    seguir.hidden = false; seguir.querySelector('button').focus();
    return;
  }
  if (h.tagName === 'INPUT') { h.value = valor; h.disabled = true; } else h.textContent = valor;
  h.classList.remove('activo');
  h.classList.add(clase);
  const quedan = paso.querySelector('.hueco:not(.ok):not(.revelado)');
  setTimeout(() => {
    if (quedan) siguienteHueco(paso);
    else siguientePaso(paso);
  }, quedan ? 350 : 800);
}
function sacudir(el){ el.classList.remove('sacude'); void el.offsetWidth; el.classList.add('sacude'); }
function huecoDe(control){
  return control.closest('.paso').querySelector('.hueco[data-w="' + control.dataset.w + '"]');
}
function elegir(btn){
  const c = btn.closest('.control'), h = huecoDe(c);
  if (norm(btn.textContent) === norm(h.dataset.sol)) {
    btn.classList.add('ok');
    c.querySelectorAll('button').forEach(b => { b.disabled = true; });
    resuelto(btn.closest('.paso'), h, btn.textContent, 'ok');
  } else {
    btn.classList.add('mal'); btn.disabled = true; sacudir(h);
    btn.closest('.paso').dataset.fallado = '1';
    apuntarFallo(btn.closest('.paso'), btn.textContent);
  }
}
function escribir(el){
  const paso = el.closest('.paso');
  const h = el.tagName === 'INPUT' ? el : huecoDe(el.closest('.control'));
  if (h.disabled) return;
  // "ø" = el hueco se deja vacio
  if (h.dataset.sol === '\\u00f8') {
    if (h.value.trim() === '' || norm(h.value) === norm('\\u00f8')) { resuelto(paso, h, '', 'ok'); return; }
  } else if (!h.value.trim()) { sacudir(h); h.focus(); return; }   // vacio: no cuenta como intento
  const alts = h.dataset.sol.split('/');
  const bien = alts.find(a => norm(a) === norm(h.value));
  if (bien !== undefined) { resuelto(paso, h, bien.trim(), 'ok'); return; }
  h.classList.add('bad'); sacudir(h); h.focus();
  paso.dataset.fallado = '1';
  apuntarFallo(paso, h.value);
  h.dataset.fallos = (+h.dataset.fallos || 0) + 1;
  if (+h.dataset.fallos >= 2) resuelto(paso, h, alts[0].trim(), 'revelado');
}
document.addEventListener('DOMContentLoaded', () => {
  if (ALUMNO && PRUEBA) {
    const b = document.createElement('div');
    b.textContent = 'PRUEBA'; b.setAttribute('role', 'status'); b.className = 'banda-prueba';
    document.body.prepend(b);
  }
  document.querySelectorAll('.pasos').forEach(sec => {
    pasosDe(sec).forEach(p => originales.set(p, p.cloneNode(true)));
    mostrarPaso(sec, 0);
  });
});
// #N en el enlace abre el ejercicio N (p. ej. tema.html#2 desde los deberes)
document.addEventListener('DOMContentLoaded', () => showPage((parseInt(location.hash.slice(1), 10) || 1) - 1));
"""


def esc(s):
    return html.escape(str(s), quote=True)


def esc_body(s):
    """Como esc(), pero deja pasar <u>/</u> (el libro los usa para marcar la
    oracion original que hay que reescribir; no es HTML libre del usuario)."""
    return esc(s).replace("&lt;u&gt;", "<u>").replace("&lt;/u&gt;", "</u>")


def input_width(sol):
    """Ancho del campo de texto en 'ch' (anchura de caracter), a partir de la
    respuesta correcta mas larga entre las alternativas aceptadas (separadas
    por "/"), para que el hueco no de pistas de mas ni se quede corto."""
    opciones = sol.split("/") if sol else [""]
    n = max((len(o.strip()) for o in opciones), default=0)
    return max(n, 2) + 2


# a partir de este ancho (p.ej. reescritura de oracion completa en T10/T11/T12)
# el hueco inline ya no cabe junto al resto de la frase sin desbordar la
# tarjeta -- pasa a ocupar su propia linea a ancho completo (.blank-wide).
ANCHO_INLINE_MAX = 32


def render_widgets(text, solutions):
    """Convierte texto con tokens en HTML, consumiendo `solutions` en orden.
    Devuelve (html, n_widgets, hint_ids). hint_ids son los ids (uno por hueco
    con alternativas "a/b") de los <span class="alt-hint"> que hay que colocar
    al FINAL del item (no aqui mismo, en medio de la frase)."""
    events = tokenize_events(text)

    out = []
    hint_ids = []
    pos = 0
    widx = 0
    for start, end, kind, payload in events:
        out.append(esc_body(text[pos:start]))
        if kind == "estimulo":
            out.append(f'<em class="hint-paren">{esc_body(payload)}</em>')
            pos = end
            continue
        sol = solutions[widx] if widx < len(solutions) else ""
        if kind == "choice":
            opciones = payload.split("/")
            opts = '<option value="">—</option>' + "".join(
                f"<option>{esc(o.strip())}</option>" for o in opciones
            )
            out.append(f'<select class="blank" data-sol="{esc(sol)}">{opts}</select>')
        else:
            hint_id = f"hint-{next(_hint_ids)}" if "/" in sol else ""
            ancho = input_width(sol)
            if ancho > ANCHO_INLINE_MAX:
                out.append(
                    f'<input type="text" class="blank blank-wide" data-sol="{esc(sol)}" '
                    f'data-hint="{hint_id}" autocomplete="off">'
                )
            else:
                out.append(
                    f'<input type="text" class="blank" data-sol="{esc(sol)}" '
                    f'data-hint="{hint_id}" style="width: {ancho}ch" autocomplete="off">'
                )
            if hint_id:
                hint_ids.append(hint_id)
        widx += 1
        pos = end
    out.append(esc_body(text[pos:]))
    return "".join(out), widx, hint_ids


def render_directory(datos):
    plates = "".join(
        f'<div class="plate"><span class="plate-name">{esc(d["nombre"])}</span>'
        f'<span class="plate-floor">{esc(d["piso"])}</span></div>'
        for d in datos
    )
    return f'<div class="directory">{plates}</div>'


def render_functional_images(datos):
    """El libro muestra un dibujo por escena (situacion/orden). No tenemos
    las imagenes reales recortadas (no implementado, ademas de derechos de
    autor del escaneo) -- se listan como escenas numeradas en texto, que es
    el contexto que de verdad hace falta para resolver el ejercicio. Las
    claves varian entre unidades ("descripcion" o "escena", con o sin
    "numero" explicito), asi que se usa lo que haya."""
    filas = []
    for i, d in enumerate(datos, start=1):
        numero = d.get("numero", str(i))
        texto = d.get("descripcion") or d.get("escena") or ""
        if not texto and d.get("producto"):
            texto = f'{d["producto"]}: {d["precio"]} / {d["unidad"]}'
        filas.append(f'<li><span class="scene-num">{esc(numero)}.</span> {esc(texto)}</li>')
    return f'<ul class="scene-list">{"".join(filas)}</ul>'


def render_titulo_tabla(datos):
    """Algunas unidades traen una tabla con titulo propio en el libro (p.ej.
    "Consejos para el ahorro de energia") que no aporta datos en si misma,
    solo contexto -- se pinta como encabezado antes de los items."""
    return f'<p class="tabla-titulo">{esc(datos["titulo"])}</p>'


def render_clocks(datos):
    """Relojes analogicos en SVG. En los datos, manecilla_corta = numero de la
    esfera al que apunta la manecilla de la hora, manecilla_larga = numero al
    que apunta la de los minutos (x5 = minutos)."""
    import math
    relojes = []
    for i, d in enumerate(datos, start=1):
        h = int(d["manecilla_corta"]) % 12
        m = (int(d["manecilla_larga"]) % 12) * 5
        ang_h = math.radians((h + m / 60) * 30)
        ang_m = math.radians(m * 6)
        def punta(ang, r):
            return f"{50 + r * math.sin(ang):.1f},{50 - r * math.cos(ang):.1f}"
        marcas = ""
        for k in range(12):
            x1, y1 = punta(math.radians(k * 30), 40).split(",")
            x2, y2 = punta(math.radians(k * 30), 46).split(",")
            marcas += f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}"/>'
        hx, hy = punta(ang_h, 24).split(",")
        mx, my = punta(ang_m, 36).split(",")
        relojes.append(
            f'<figure class="clock"><svg viewBox="0 0 100 100" aria-hidden="true">'
            f'<circle cx="50" cy="50" r="48" class="clock-face"/>{marcas}'
            f'<line x1="50" y1="50" x2="{hx}" y2="{hy}" class="clock-h"/>'
            f'<line x1="50" y1="50" x2="{mx}" y2="{my}" class="clock-m"/>'
            f'<circle cx="50" cy="50" r="2.5" class="clock-dot"/></svg>'
            f'<figcaption>{esc(d.get("numero", str(i)))}</figcaption></figure>'
        )
    return f'<div class="clocks">{"".join(relojes)}</div>'


GRAFICO_RENDERERS = {
    "clocks": render_clocks,
    "directory": render_directory,
    "functional_images": render_functional_images,
    "titulo_tabla": render_titulo_tabla,
    # pendientes: family_tree, clocks, visual_count, map, vocabulary_box, ...
}


DIALOGO_RE = re.compile(r"(?=–)")


def render_item(n, item, numerar=False):
    body, nw, hint_ids = render_widgets(item["texto_enunciado"], item["solucion_correcta"])
    ns = len(item["solucion_correcta"])
    if nw != ns:
        raise ValueError(
            f"Item {n}: {nw} hueco(s) pero {ns} solución(es) -> revisa el JSON:\n  {item['texto_enunciado']!r}"
        )
    lines = [l for l in DIALOGO_RE.split(body) if l.strip()] or [body]
    rows = "".join(f'<div class="item-row"><span>{line}</span></div>' for line in lines)
    if numerar:
        # "numerar_items": el item corresponde a un elemento numerado del grafico
        # (p.ej. el reloj 3), asi que se pinta su numero delante de la linea.
        rows = f'<div class="item-line"><span class="item-n">{n}.</span><div class="item-rows">{rows}</div></div>'
    # las notas "(x or y both accepted)" van DESPUES de toda la frase del item,
    # no pegadas al hueco -- por eso se generan aparte y no dentro de `rows`.
    hints = "".join(f'<span class="alt-hint" id="{hid}" hidden></span>' for hid in hint_ids)
    return f"""
        <div class="item" data-solved="0">
            {rows}
            {hints}
        </div>"""


def render_ejemplo(item, n=None):
    """El libro imprime el primer item de cada bloque de huecos ya resuelto,
    como modelo (en cursiva) -- lo mostramos completado y no interactivo en
    vez de como un hueco mas (ver ejemplos/*: solucion_correcta ya trae la
    respuesta del solucionario para este item tambien)."""
    texto = item["texto_enunciado"]
    respuestas = item["solucion_correcta"]
    events = tokenize_events(texto)
    out = []
    pos = 0
    widx = 0
    for start, end, kind, payload in events:
        out.append(esc_body(texto[pos:start]))
        if kind == "estimulo":
            out.append(f'<em class="hint-paren">{esc_body(payload)}</em>')
            pos = end
            continue
        sol = respuestas[widx] if widx < len(respuestas) else ""
        primera = sol.split("/")[0].strip() if "/" in sol else sol
        ancho = input_width(primera)
        clase = "blank blank-example blank-wide" if ancho > ANCHO_INLINE_MAX else "blank blank-example"
        estilo = "" if ancho > ANCHO_INLINE_MAX else f' style="width: {ancho}ch"'
        out.append(
            f'<input type="text" class="{clase}" value="{esc(primera)}"{estilo} readonly tabindex="-1">'
        )
        widx += 1
        pos = end
    out.append(esc_body(texto[pos:]))
    body = "".join(out)
    lines = [l for l in DIALOGO_RE.split(body) if l.strip()] or [body]
    rows = "".join(
        f'<div class="item-row"><span>{line}</span></div>'
        for line in lines
    )
    if n is not None:
        rows = f'<div class="item-line"><span class="item-n">{n}.</span><div class="item-rows">{rows}</div></div>'
    return f'<div class="ejemplo"><span class="ejemplo-tag">Example</span>{rows}</div>'


ENUNCIADO_OPT_RE = re.compile(r"\*([^*]+)\*")


def render_enunciado(text):
    """*palabra* en el enunciado marca una opcion citada del libro (impresa en
    cursiva); por ahora la mostramos entre comillas -- si algun dia se quiere
    cursiva u otra cosa, solo cambia esta funcion, no los datos."""
    out = []
    pos = 0
    for m in ENUNCIADO_OPT_RE.finditer(text):
        out.append(esc(text[pos:m.start()]))
        out.append(f'"{esc(m.group(1))}"')
        pos = m.end()
    out.append(esc(text[pos:]))
    return "".join(out)


def frase_resuelta(item):
    """La frase del item con sus soluciones (la primera si hay varias), sin el
    estimulo entre parentesis: es lo que se guarda en los resultados."""
    texto, sols = item["texto_enunciado"], item["solucion_correcta"]
    out, pos, w = [], 0, 0
    for start, end, kind, _ in tokenize_events(texto):
        out.append(texto[pos:start])
        pos = end
        if kind != "estimulo":
            out.append(sols[w].split("/")[0].strip())
            w += 1
    out.append(texto[pos:])
    return re.sub(r"\s+([.,?!])", r"\1", re.sub(r"\s+", " ", "".join(out))).strip()


def render_paso(item, n):
    """Una frase de un ejercicio "una_a_una": la frase con sus huecos, la
    traduccion opcional y, debajo, los controles de cada hueco (botones para
    una eleccion "(a/b)", campo + boton para un hueco libre). Solo se ve el
    control del hueco que toca."""
    texto, sols = item["texto_enunciado"], item["solucion_correcta"]
    events = tokenize_events(texto)
    nw = sum(1 for e in events if e[2] != "estimulo")
    if nw != len(sols):
        raise ValueError(f"Item {n}: {nw} hueco(s) pero {len(sols)} solución(es):\n  {texto!r}")
    frase, controles, pos, w = [], [], 0, 0
    for start, end, kind, payload in events:
        frase.append(esc_body(texto[pos:start]))
        pos = end
        if kind == "estimulo":
            frase.append(f'<em class="hint-paren">{esc_body(payload)}</em>')
            continue
        sol = sols[w]
        if kind == "choice":
            frase.append(f'<span class="hueco" data-w="{w}" data-sol="{esc(sol)}">&nbsp;</span>')
            botones = "".join(
                f'<button class="opcion" onclick="elegir(this)">{esc(o.strip())}</button>'
                for o in payload.split("/"))
            controles.append(f'<div class="control opciones" data-w="{w}" hidden>{botones}</div>')
        else:
            # hueco libre: se escribe dentro de la frase; Intro o el boton comprueban
            ancho = input_width(sol)
            estilo = 'class="hueco hueco-ancho"' if ancho > ANCHO_INLINE_MAX else f'class="hueco" style="width: {ancho - 1}ch"'
            frase.append(
                f'<input type="text" {estilo} data-w="{w}" data-sol="{esc(sol)}" '
                f'oninput="this.classList.remove(\'bad\')" onkeydown="if(event.key===\'Enter\'){{event.preventDefault();escribir(this)}}" '
                f'aria-label="Answer" autocomplete="off" autocapitalize="off" spellcheck="false">')
            controles.append(
                f'<div class="control comprobar" data-w="{w}" hidden>'
                f'<button aria-label="Check" onclick="escribir(this)">&#10003;</button></div>')
        w += 1
    frase.append(esc_body(texto[pos:]))
    lineas = [l for l in DIALOGO_RE.split("".join(frase)) if l.strip()]
    frase_html = "".join(f'<span class="linea">{l}</span>' for l in lineas)
    trad = f'<p class="trad">{esc(item["traduccion"])}</p>' if item.get("traduccion") else ""
    # tras fallar dos veces: la solucion se queda a la vista hasta que el alumno sigue
    seguir = ('<div class="control seguir" hidden><button aria-label="Continue" '
              'onclick="seguirTrasSolucion(this)">&rarr;</button></div>')
    return (f'<div class="paso" data-i="{n}" data-es="{esc(frase_resuelta(item))}" hidden><p class="frase">{frase_html}</p>{trad}'
            f'{"".join(controles)}{seguir}</div>')


CHISPAS = "".join(f'<i style="--a:{a}deg"></i>' for a in range(0, 360, 30))
FIN_OK = (f'<span class="fin-ok" role="img" aria-label="Done">{CHISPAS}'
          '<svg class="check" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5" fill="none" '
          'stroke="#fff" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/></svg></span>')
FIN_BOTON = ('<svg class="anillo" viewBox="0 0 76 76" aria-hidden="true"><circle cx="38" cy="38" r="36"/></svg>'
             '<svg class="icono" viewBox="0 0 24 24" aria-hidden="true" fill="#fff"><rect x="3" y="3" width="7.5" height="7.5" rx="2"/>'
             '<rect x="13.5" y="3" width="7.5" height="7.5" rx="2"/><rect x="3" y="13.5" width="7.5" height="7.5" rx="2"/>'
             '<rect x="13.5" y="13.5" width="7.5" height="7.5" rx="2"/></svg>')


def render_pasos(items, enunciado, header):
    pasos = "".join(render_paso(it, i) for i, it in enumerate(items, start=1))
    return (f'<section class="ejercicio pasos" data-nv="{esc(enunciado)}">{header}'
            f'<div class="progreso" aria-hidden="true"><span></span></div>{pasos}'
            f'<div class="paso fin" hidden>{FIN_OK}<p class="fin-msg" aria-live="polite"></p>'
            f'<button class="volver-ej" onclick="volverIndice()" aria-label="Back to exercises">{FIN_BOTON}</button></div>'
            f'</section>')


def render_wordbox(palabras):
    chips = "".join(f'<span class="word-chip">{esc(p)}</span>' for p in palabras)
    return f'<div class="wordbox">{chips}</div>'


GROUP_CONTROLS = """
        <div class="group-controls">
            <button onclick="checkGroup(this)">Check answers</button>
            <button class="ghost" onclick="revealGroup(this)">Show solutions</button>
            <span class="group-feedback"></span>
        </div>"""


def render_ejercicio_paginas(ej, granularidad="ejercicio"):
    """Devuelve una lista de fragmentos <section class="ejercicio">...</section>,
    una por pagina. granularidad="ejercicio" (por defecto, la que usa el sitio
    y el dashboard): una pagina con todos los items del ejercicio, como antes.
    granularidad="item" (variante experimental, ver --paginar=item): una
    pagina por item, repitiendo enunciado/grafico/recuadro en cada una -- la
    correccion (Check/Show solutions) siempre ocurre una vez por pagina, sea
    cual sea el contenido de esta."""
    grafico = ""
    ctx = ej.get("contexto_grafico")
    # grafico_necesario: false = el grafico es puramente decorativo (el texto
    # de los items ya trae todo lo necesario para resolver) -- calculado a
    # mano para las 126 unidades del libro, ver ejemplos/*.json. Si falta el
    # campo (ejercicio sin revisar todavia) se muestra por defecto, seguro.
    if ctx and ej.get("grafico_necesario", True):
        renderer = GRAFICO_RENDERERS.get(ctx["tipo"])
        if renderer is None:
            grafico = f'<p class="pista">[graphic "{esc(ctx["tipo"])}" not implemented yet]</p>'
        else:
            grafico = renderer(ctx["datos"])
    banco = ej.get("banco_palabras")
    # lista de listas = un recuadro DISTINTO por item (poco comun, ej. 122.1);
    # lista plana = un recuadro compartido por todo el ejercicio (lo normal).
    banco_por_item = bool(banco) and isinstance(banco[0], list)
    wordbox = render_wordbox(banco) if (banco and not banco_por_item) else ""

    items_data = ej["items"]
    ejemplo = ""
    ejemplo_wordbox = ""
    # el ejemplo resuelto solo se muestra si el enunciado lo referencia
    # explicitamente ("como en el ejemplo" / "as in the example(s)", fiel a
    # la traduccion del libro) o si se fuerza a mano con "forzar_ejemplo"
    # (p.ej. desde el dashboard) para casos que lo necesitan igual.
    numerar = bool(ej.get("numerar_items"))
    hay_ejemplo = len(items_data) >= 2 and (
        ej.get("forzar_ejemplo") or re.search(r"example", ej["enunciado"], re.I)
    )
    if hay_ejemplo:
        if banco_por_item:
            ejemplo_wordbox = render_wordbox(banco[0])
            banco = banco[1:]
        ejemplo = render_ejemplo(items_data[0], 1 if numerar else None)
        items_data = items_data[1:]
    inicio = 1 if hay_ejemplo else 0

    header = f'<p class="enunciado">{render_enunciado(ej["enunciado"])}</p>{grafico}{wordbox}'

    # migracion a movil (Javi, 30 nov 2026): una frase por pantalla, por defecto
    # en todo ejercicio salvo los que no encajan (items numerados contra un
    # grafico, recuadro distinto por item). "una_a_una": false lo desactiva.
    if ej.get("una_a_una", not (numerar or banco_por_item)) and granularidad != "item":
        return [render_pasos(items_data, ej["enunciado"], header + ejemplo_wordbox + ejemplo)]

    if granularidad == "item":
        paginas = []
        for i, it in enumerate(items_data):
            piezas = [header]
            if i == 0 and ejemplo:
                piezas += [ejemplo_wordbox, ejemplo]
            if banco_por_item:
                piezas.append(render_wordbox(banco[i]))
            piezas.append(render_item(i + 1 + inicio, it, numerar))
            piezas.append(GROUP_CONTROLS)
            paginas.append(f'<section class="ejercicio">{"".join(piezas)}</section>')
        return paginas or [f'<section class="ejercicio">{header}{GROUP_CONTROLS}</section>']

    if banco_por_item:
        items = "".join(
            render_wordbox(banco[i]) + render_item(i + 1 + inicio, it, numerar)
            for i, it in enumerate(items_data)
        )
    else:
        items = "".join(render_item(i, it, numerar) for i, it in enumerate(items_data, start=1 + inicio))
    pagina = f"""<section class="ejercicio">
        {header}
        {ejemplo_wordbox}
        {ejemplo}
        {items}
        {GROUP_CONTROLS}
    </section>"""
    return [pagina]


def cargar_teoria(tema):
    """Hoja de teoria opcional: content/<tema>.teoria.html (HTML de confianza)."""
    ruta = os.path.join(CONTENT_DIR, f"{tema}.teoria.html")
    if os.path.exists(ruta):
        with open(ruta, encoding="utf-8") as f:
            return f.read()
    return None


PERSONAS_CONJ = ["Yo", "Tú", "Él / Ella / Usted", "Nosotros / Nosotras",
                 "Vosotros / Vosotras", "Ellos / Ellas / Ustedes"]


def cargar_conjugacion(tema):
    """Tablas de conjugacion opcionales: content/<tema>.conjugacion.json."""
    ruta = os.path.join(CONTENT_DIR, f"{tema}.conjugacion.json")
    if os.path.exists(ruta):
        with open(ruta, encoding="utf-8") as f:
            return json.load(f)
    return None


def _fusionar_columnas(columnas):
    """Une columnas con la misma conjugacion en una sola (p. ej. ser/ir, o -er/-ir).

    Clave de fusion: las formas completas (raiz + terminacion); con "patron": true,
    solo las terminaciones (la raiz es un ejemplo y no cuenta)."""
    grupos = {}
    for c in columnas:
        if c.get("patron"):
            clave = ("p", tuple(t for _, t in c["formas"]))
        else:
            clave = ("f", tuple(tuple(x) for x in c["formas"]))
        g = grupos.setdefault(clave, {"formas": c["formas"], "verbos": [], "etiquetas": []})
        g["verbos"].extend(c["verbos"])
        if c.get("etiqueta"):
            g["etiquetas"].append(c["etiqueta"])
    return list(grupos.values())


def _raices(texto):
    """[[raiz|terminacion|raiz nueva]] -> fila con la raiz del infinitivo y la raiz irregular."""
    def fila(m):
        raiz, fin, nueva = (esc(x) for x in m.groups())
        r = f'<span class="r">{raiz}</span>' if raiz else ""
        return (f'<div class="rc"><span class="inf">{r}<span class="fin">{fin}</span></span>'
                f'<span class="flecha">{"" if raiz == nueva else "&rarr;"}</span><span class="nueva">{nueva}-</span></div>')
    return re.sub(r"\[\[([^|\]]*)\|([^|\]]*)\|([^\]]*)\]\]", fila, texto)


def render_conjugacion(data):
    partes = []
    for b in data["bloques"]:
        if b.get("pares"):  # formas sueltas (participios irregulares): verbo y su forma
            filas = "".join(f'<tr><th scope="row">{esc(v)}</th><td><b>{esc(f)}</b></td></tr>' for v, f in b["pares"])
            partes.append((f"<p>{_raices(b['intro'])}</p>" if b.get("intro") else "")
                          + f'<table class="conj pares"><tbody>{filas}</tbody></table>')
            continue
        cols = _fusionar_columnas(b["columnas"])
        cabeceras = ""
        for c in cols:
            if c["etiquetas"]:
                cabeceras += f"<th>{esc(' / '.join(c['etiquetas']))}<small>{esc(' / '.join(c['verbos']))}</small></th>"
            else:
                cabeceras += f"<th>{esc(' / '.join(v.capitalize() for v in c['verbos']))}</th>"
        filas = ""
        for i, persona in enumerate(PERSONAS_CONJ):
            celdas = "".join(
                f'<td><span class="r">{esc(c["formas"][i][0])}</span>-<b>{esc(c["formas"][i][1])}</b></td>'
                for c in cols)
            filas += f"<tr><th scope=\"row\">{persona}</th>{celdas}</tr>"
        partes.append(
            (f"<p>{_raices(b['intro'])}</p>" if b.get("intro") else "")
            + f'<table class="conj"><thead><tr><th></th>{cabeceras}</tr></thead><tbody>{filas}</tbody></table>'
            + (f"<p>{b['nota']}</p>" if b.get("nota") else ""))
    return f"<h2>{esc(data['titulo'])}</h2>" + "<hr>".join(partes)


def referencia_de(tema):
    """Slug de la pagina de referencia.yaml que enlaza este tema en `practica`."""
    import yaml
    ruta = os.path.join(HERE, "referencia.yaml")
    if not os.path.exists(ruta):
        return None
    with open(ruta, encoding="utf-8") as f:
        for t in yaml.safe_load(f) or []:
            if tema in (t.get("practica") or []):
                return t["slug"]
    return None


def build_html(data, granularidad="ejercicio"):
    # "teoria_de": <tema> reutiliza la hoja de teoria de otro tema (mismos casos de uso)
    teoria = cargar_teoria(data.get("teoria_de", data["tema"]))
    teoria_html = f"""
<button class="ghost btn-teoria" onclick="document.getElementById('teoria').showModal()" aria-label="Theory">&#128214;<span class="btn-label"> Theory</span></button>
<dialog id="teoria" class="teoria">
<div class="conj-cabecera no-print"><span></span><a class="conj-print" href="pdf/{data.get('teoria_de', data['tema'])}-teoria.pdf" download><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3v12m0 0-4-4m4 4 4-4M5 21h14"/></svg>Download PDF</a></div>
{teoria}
<button class="teoria-cerrar no-print" onclick="document.getElementById('teoria').close()">&larr; Back to the exercises</button>
</dialog>""" if teoria else ""
    if not teoria:
        # sin hoja de teoria propia: el boton lleva a la pagina de la referencia
        # gramatical que lista este tema en su `practica` (referencia.yaml)
        slug = referencia_de(data["tema"])
        if slug:
            teoria = True
            teoria_html = f"""
<button class="ghost btn-teoria" onclick="location.href='referencia/{slug}.html'" aria-label="Theory">&#128214;<span class="btn-label"> Theory</span></button>"""
    conj = cargar_conjugacion(data["tema"])
    conj_html = f"""
<button class="ghost btn-conj{' con-teoria' if teoria else ''}" onclick="document.getElementById('conj').showModal()" aria-label="Conjugation tables" title="Conjugation tables">&#9638;</button>
<dialog id="conj" class="teoria conj">
<div class="conj-cabecera no-print"><span></span><button class="conj-print solo-escritorio" onclick="window.print()"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 9V3h12v6M6 18H4v-8h16v8h-2M6 14h12v7H6z"/></svg>Print</button><a class="conj-print" href="pdf/{data['tema']}-conjugacion.pdf" download><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3v12m0 0-4-4m4 4 4-4M5 21h14"/></svg>Download PDF</a></div>
{render_conjugacion(conj)}
<button class="teoria-cerrar no-print" onclick="document.getElementById('conj').close()">&larr; Back to the exercises</button>
</dialog>""" if conj else ""
    titulo = data.get("titulo", data["tema"])
    # "oculto": true permite desactivar un bloque de ejercicios sin borrarlo
    # del JSON (p.ej. desde el dashboard) -- simplemente no se renderiza.
    # tipologias_desactivadas (render_config.json) hace lo mismo pero a nivel
    # de tipologia entera (p.ej. T2, sin imagenes reales todavia). Un
    # ejercicio concreto de una tipologia desactivada puede igual mostrarse
    # con "forzar_mostrar": true -- caso confirmado a mano de que ESE
    # ejercicio no tiene el problema que motivo desactivar la tipologia
    # (p.ej. numeros-ordinales usa "directory", una tabla real, no el
    # sustituto de texto de "functional_images").
    tipologias_desactivadas = set(cargar_config().get("tipologias_desactivadas", []))
    ejercicios_visibles = [
        ej for ej in data["ejercicios"]
        if not ej.get("oculto")
        and (ej.get("tipologia") not in tipologias_desactivadas or ej.get("forzar_mostrar"))
    ]
    paginas = []
    for ej in ejercicios_visibles:
        paginas.extend(render_ejercicio_paginas(ej, granularidad))
    # cada "pagina" es un <section class="ejercicio"> completo (con su propio
    # Check/Show solutions); el JS solo muestra una a la vez y navega con
    # Anterior/Siguiente -- sin routing de servidor, todo client-side, sigue
    # siendo un unico HTML estatico por tema.
    pages_html = "".join(
        f'<div class="page" data-page="{i}" hidden>{p}</div>'
        for i, p in enumerate(paginas)
    )
    nav = """
    <div class="page-nav">
        <button class="ghost" id="btn-prev" onclick="showPage(currentPage - 1)">&larr; Previous</button>
        <span id="page-indicator"></span>
        <button id="btn-next" onclick="showPage(currentPage + 1)">Next &rarr;</button>
    </div>""" if paginas else ""
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{esc(titulo)}</title>
<link href="https://fonts.googleapis.com/css2?family=Playfair+Display:wght@600&family=DM+Sans:wght@400;600&display=swap" rel="stylesheet">
<style>{CSS}</style>
</head>
<body data-tema="{esc(data["tema"])}">
{teoria_html}{conj_html}
<h1>{esc(titulo)}</h1>
{pages_html}
{nav}
<a class="volver-indice" href="/">&larr; Back to index</a>
<script>{JS}</script>
</body>
</html>"""


def generate(tema, granularidad="ejercicio"):
    with open(os.path.join(CONTENT_DIR, f"{tema}.json"), encoding="utf-8") as f:
        data = json.load(f)
    html = build_html(data, granularidad)
    if granularidad == "item":
        # variante experimental para comparar "un item por pagina" -- aparte
        # de out/, no se integra al build de Netlify ni al dashboard todavia.
        out_dir = os.path.join(HERE, "out_preview")
        os.makedirs(out_dir, exist_ok=True)
        out_path = os.path.join(out_dir, f"{tema}--item.html")
    else:
        os.makedirs(OUT_DIR, exist_ok=True)
        out_path = os.path.join(OUT_DIR, f"{tema}.html")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"✅ {out_path}")


def main():
    granularidad = "ejercicio"
    temas_arg = []
    for arg in sys.argv[1:]:
        if arg.startswith("--paginar="):
            granularidad = arg.split("=", 1)[1]
        else:
            temas_arg.append(arg)
    temas = temas_arg or sorted(
        fn[:-5] for fn in os.listdir(CONTENT_DIR) if fn.endswith(".json") and not fn.endswith(".conjugacion.json")
    )
    for tema in temas:
        generate(tema, granularidad)


if __name__ == "__main__":
    main()
