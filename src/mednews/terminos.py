"""Elige los términos de la consulta y la escribe para PubMed."""

from __future__ import annotations

import re
import threading
from collections.abc import Callable, Collection, Sequence
from importlib import resources
from itertools import combinations

# Nombres propios de instituciones que no están en MeSH. Exige mayúscula para conservar «out-of-hospital care».
_INSTITUCION = re.compile(r"\b(Hospital|Clinic|University|Institute|Ministry|Foundation|Health Cent(?:er|re))\b")


def leer_generales() -> frozenset[str]:
    texto = resources.files("mednews").joinpath("data/expresiones_generales.txt").read_text(encoding="utf-8")
    return frozenset(l.strip().lower() for l in texto.splitlines() if l.strip() and not l.startswith("#"))


class Reconocedor:
    """scispaCy: devuelve los términos biomédicos de un texto en inglés."""

    def __init__(self, modelo: str) -> None:
        self._nombre = modelo
        self._modelo = None
        self._candado = threading.Lock()

    def __call__(self, texto: str) -> list[str]:
        with self._candado:
            if self._modelo is None:
                import spacy

                self._modelo = spacy.load(self._nombre)
        return [e.text for e in self._modelo(texto).ents]


def limpiar(termino: str) -> str:
    """Quita lo que PubMed leería como instrucciones: comillas, paréntesis, etiquetas y operadores."""
    termino = re.sub(r"['’]s\b", "", termino)
    termino = re.sub(r"[^\w\s\-]", " ", termino)
    termino = re.sub(r"\b(AND|OR|NOT)\b", " ", termino)
    return " ".join(termino.split()).strip("- ").lower()


def descartar(terminos: Sequence[str], generales: Collection[str], mesh: Collection[str]) -> list[str]:
    """Quita cifras, expresiones generales, lugares e instituciones, y los repetidos."""
    quedan: dict[str, None] = {}
    for original in terminos:
        termino = limpiar(original)
        if (not re.search(r"[^\W\d_]{2}", termino) or termino in generales or termino in mesh
                or original.strip().lower() in mesh or _INSTITUCION.search(original)):
            continue
        quedan.setdefault(termino)
    return list(quedan)


def elegir(afirmacion: str, terminos: Sequence[str], similitudes: Callable[[str, Sequence[str]], list[float]],
           cuantos: int) -> list[str]:
    """Se queda con los términos más parecidos a la afirmación completa, del más al menos parecido."""
    puntajes = similitudes(afirmacion, terminos)
    orden = sorted(range(len(terminos)), key=lambda i: -puntajes[i])
    return [terminos[i] for i in orden[:cuantos]]


def consulta_completa(terminos: Sequence[str]) -> str:
    """Todos los términos con AND y sin comillas, para que PubMed agregue sus sinónimos."""
    return " AND ".join(terminos)


def consulta_ampliada(terminos: Sequence[str]) -> str | None:
    """Acepta artículos con al menos dos de los términos. Con dos términos no hay nada que ampliar."""
    if len(terminos) < 3:
        return None
    return " OR ".join(f"({a} AND {b})" for a, b in combinations(terminos, 2))
