"""Nombres de lugares y organizaciones de MeSH, para descartarlos de la búsqueda.

MeSH solo se usa para descartar: un término que no está en MeSH se conserva. Por eso se guardan únicamente los
nombres de dos ramas: Z (lugares) y N03.540 (organizaciones).
"""

from __future__ import annotations

import gzip
import json
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from pathlib import Path
from typing import IO

# La edición 2027 está publicada, pero el 24/12/2026 su archivo comprimido no se podía descargar.
URL_MESH = "https://nlmpubs.nlm.nih.gov/projects/mesh/2026/xmlmesh/desc2026.gz"


def _se_descarta(numero: str) -> bool:
    return numero.startswith("Z") or numero == "N03.540" or numero.startswith("N03.540.")


def nombres_a_descartar(xml: IO[bytes]) -> Iterator[str]:
    """Recorre el XML de MeSH sin cargarlo entero y devuelve los nombres de las ramas elegidas."""
    for _, elemento in ET.iterparse(xml):
        if elemento.tag != "DescriptorRecord":
            continue
        if any(_se_descarta(n.text or "") for n in elemento.iterfind("TreeNumberList/TreeNumber")):
            for nombre in elemento.iterfind("ConceptList/Concept/TermList/Term/String"):
                if nombre.text:
                    yield nombre.text.strip().lower()
        elemento.clear()


def descargar(salida: Path, url: str = URL_MESH) -> int:
    """Descarga MeSH y guarda solo los nombres que se descartan. Devuelve cuántos son."""
    with urllib.request.urlopen(url, timeout=60) as respuesta:
        if "html" in (respuesta.headers.get("Content-Type") or ""):
            raise RuntimeError(f"La dirección no entrega MeSH, sino una página web: {url}")
        origen = gzip.GzipFile(fileobj=respuesta) if url.endswith(".gz") else respuesta
        nombres = sorted(set(nombres_a_descartar(origen)))
    if not nombres:
        raise RuntimeError(f"No se encontraron lugares ni organizaciones en {url}")
    salida.parent.mkdir(parents=True, exist_ok=True)
    salida.write_text(json.dumps({"origen": url, "nombres": nombres}, ensure_ascii=False), encoding="utf-8")
    return len(nombres)


def cargar(ruta: Path) -> frozenset[str]:
    if not ruta.exists():
        raise FileNotFoundError(f"Falta {ruta}. Créalo una vez con: mednews preparar")
    return frozenset(json.loads(ruta.read_text(encoding="utf-8"))["nombres"])
