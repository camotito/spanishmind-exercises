#!/usr/bin/env python3
"""Convierte una teoria escrita en Markdown (Obsidian, en contenido-clases/)
a content/<tema>.teoria.html. Uso: python3 teoria_md.py <fichero.md> <tema>

Quita el frontmatter y los comentarios %%...%% de Obsidian, convierte el # del
titulo en <h2> (la hoja de teoria empieza por h2) y trata los saltos de linea
simples como <br>, igual que Obsidian.

Antes de convertir una pagina nueva (sin content/<tema>.teoria.html todavia)
comprueba que el apunte se ha contrastado con las dos fuentes obligatorias
(regla de Javi, 30 nov 2026), con dos campos en su frontmatter:
  handbok: lista de cabeceras del Handbok A1 de Javi que trata el tema
           (deben existir en el Handbok), o "no lo trata".
  libro_rojo: lista de unidades del libro rojo, con su teoria transcrita en
           libro_pipeline/teoria/unidad-N.md, o "no lo trata".
Si faltan o no cuadran, no convierte y lista las cabeceras del Handbok."""
import os
import re
import sys

import markdown

HERE = os.path.dirname(os.path.abspath(__file__))
HANDBOK = os.path.join(HERE, "..", "..", "contenido-clases", "referencias", "fuentes-editables", "Handbok i spanska Nivå A1.md")
NO_LO_TRATA = "no lo trata"


def _lista(v):
    if v is None:
        return None
    return [str(x).strip() for x in (v if isinstance(v, list) else [v])]


def comprobar_fuentes(md_text):
    """Devuelve la lista de problemas (vacia si el apunte cita bien sus fuentes)."""
    import yaml
    m = re.match(r"\A---\n(.*?)\n---\n", md_text, flags=re.S)
    meta = (yaml.safe_load(m.group(1)) if m else None) or {}
    problemas = []
    with open(HANDBOK, encoding="utf-8") as f:
        cabeceras = [l.lstrip("#").strip() for l in f if l.startswith("#")]
    hb = _lista(meta.get("handbok"))
    if not hb:
        problemas.append("falta 'handbok:' (cabeceras del Handbok que tratan el tema, o \"no lo trata\")")
    elif hb != [NO_LO_TRATA]:
        for c in hb:
            if c not in cabeceras:
                problemas.append(f"'{c}' no es una cabecera del Handbok")
    lr = _lista(meta.get("libro_rojo"))
    if not lr:
        problemas.append("falta 'libro_rojo:' (unidades del libro rojo del tema, o \"no lo trata\")")
    elif lr != [NO_LO_TRATA]:
        for u in lr:
            t = os.path.join(HERE, "libro_pipeline", "teoria", f"unidad-{u}.md")
            if not os.path.exists(t):
                problemas.append(f"unidad {u}: falta su transcripcion en libro_pipeline/teoria/unidad-{u}.md")
    if problemas:
        problemas.append("Cabeceras del Handbok:\n  " + "\n  ".join(cabeceras))
    return problemas


def convertir(md_text):
    md_text = re.sub(r"\A---\n.*?\n---\n", "", md_text, flags=re.S)
    md_text = re.sub(r"%%.*?%%", "", md_text, flags=re.S)
    html = markdown.markdown(md_text.strip(), extensions=["nl2br", "sane_lists", "toc"])  # toc: id en cada cabecera (anclas de la referencia)
    html = re.sub(r"<h1[^>]*>(.*?)</h1>", r"<h2>\1</h2>", html)
    return "\n" + html + "\n"


if __name__ == "__main__":
    md_path, tema = sys.argv[1], sys.argv[2]
    with open(md_path, encoding="utf-8") as f:
        html = convertir(f.read())
    destino = os.path.join(HERE, "content", f"{tema}.teoria.html")
    with open(md_path, encoding="utf-8") as f:
        problemas = comprobar_fuentes(f.read())
    if problemas and not os.path.exists(destino):
        sys.exit("NO CONVERTIDO: el apunte no cita el Handbok y el libro rojo.\n- " + "\n- ".join(problemas))
    if problemas:
        print("AVISO (pagina anterior a la regla): " + problemas[0], file=sys.stderr)
    with open(destino, "w", encoding="utf-8") as f:
        f.write(html)
    print("OK", destino)
