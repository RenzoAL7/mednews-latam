"""Uso desde la terminal: `mednews preparar` una vez y después `mednews buscar "afirmación"`."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence

from . import mesh, traduccion
from .buscador import Buscador, Resultado
from .config import Ajustes


def como_dict(r: Resultado, cuantos: int) -> dict[str, object]:
    return {
        "afirmacion": r.afirmacion, "traduccion": r.traduccion, "terminos": r.terminos, "consulta": r.consulta,
        "ampliada": r.ampliada, "total": r.total, "aviso": r.aviso, "motivo": r.motivo, "error": r.error,
        "articulos": [{
            "pmid": o.articulo.pmid, "titulo": o.articulo.titulo, "revista": o.articulo.revista,
            "anio": o.articulo.anio, "enlace": o.articulo.enlace, "similitud": round(o.similitud, 3),
        } for o in r.articulos[:cuantos]],
    }


def como_texto(r: Resultado, cuantos: int) -> str:
    lineas = [r.afirmacion, f"  En inglés: {r.traduccion}", f"  Términos: {', '.join(r.terminos) or '—'}"]
    if r.consulta:
        nota = " (al menos dos de los tres términos)" if r.ampliada else ""
        lineas.append(f"  Artículos en PubMed: {r.total}{nota}")
    if r.error:
        lineas.append(f"  No se pudo consultar PubMed: {r.error}")
    if r.aviso:
        lineas.append(f"  {r.aviso}. {r.motivo}. No significa que la afirmación sea falsa.")
    for i, o in enumerate(r.articulos[:cuantos], 1):
        a = o.articulo
        lineas += [f"  {i}. {a.titulo}", f"     {a.revista}, {a.anio} · {o.similitud:.2f} · {a.enlace}"]
    return "\n".join(lineas)


def main(argumentos: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mednews", description=__doc__)
    comandos = parser.add_subparsers(dest="comando", required=True)
    p_preparar = comandos.add_parser("preparar", help="descarga MeSH y crea el traductor cuantizado")
    p_preparar.add_argument("--mesh", default=mesh.URL_MESH, help="dirección del archivo de MeSH")
    p_buscar = comandos.add_parser("buscar", help="ordena artículos de PubMed para una o más afirmaciones")
    p_buscar.add_argument("afirmaciones", nargs="+")
    p_buscar.add_argument("--articulos", type=int, default=5, help="cuántos mostrar por afirmación")
    p_buscar.add_argument("--json", action="store_true")
    opciones = parser.parse_args(argumentos)
    ajustes = Ajustes.desde_entorno()

    try:
        if opciones.comando == "preparar":
            cuantos = mesh.descargar(ajustes.ruta_mesh, opciones.mesh)
            print(f"MeSH: {cuantos} nombres de lugares y organizaciones en {ajustes.ruta_mesh}")
            traduccion.preparar(ajustes.traductor, ajustes.ruta_traductor)
            print(f"Traductor: {ajustes.ruta_traductor}")
            return 0
        resultados = Buscador.desde_ajustes(ajustes).buscar(opciones.afirmaciones)
    except (FileNotFoundError, RuntimeError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    if opciones.json:
        print(json.dumps([como_dict(r, opciones.articulos) for r in resultados], ensure_ascii=False, indent=2))
    else:
        print("\n\n".join(como_texto(r, opciones.articulos) for r in resultados))
    return 1 if any(r.error for r in resultados) else 0
