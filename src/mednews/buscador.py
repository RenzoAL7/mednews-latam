"""Une los pasos: de una o más afirmaciones en español al ranking de artículos de cada una."""

from __future__ import annotations

from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, field

from .config import Ajustes
from .pubmed import Articulo, ErrorPubMed, PubMed
from .terminos import consulta_ampliada, consulta_completa, descartar, elegir

AVISO = "Sin evidencia directa en PubMed"


@dataclass(frozen=True)
class ArticuloOrdenado:
    articulo: Articulo
    similitud: float


@dataclass
class Resultado:
    afirmacion: str
    traduccion: str = ""
    terminos: list[str] = field(default_factory=list)
    consulta: str = ""
    ampliada: bool = False  # se aceptaron artículos con dos de los tres términos
    total: int = 0  # artículos que encontró PubMed, no solo los que se ordenan
    articulos: list[ArticuloOrdenado] = field(default_factory=list)
    aviso: str = ""  # no significa que la afirmación sea falsa
    motivo: str = ""
    error: str = ""  # falló la consulta: no se sabe si hay evidencia


class Buscador:
    def __init__(self, ajustes: Ajustes, pubmed: PubMed, traducir: Callable[[Sequence[str]], list[str]],
                 reconocer: Callable[[str], list[str]], similitudes: Callable[[str, Sequence[str]], list[float]],
                 generales: Collection[str], mesh: Collection[str]) -> None:
        self._ajustes, self._pubmed = ajustes, pubmed
        self._traducir, self._reconocer, self._similitudes = traducir, reconocer, similitudes
        self._generales, self._mesh = generales, mesh

    @classmethod
    def desde_ajustes(cls, ajustes: Ajustes) -> "Buscador":
        from . import mesh
        from .embeddings import Embeddings
        from .terminos import Reconocedor, leer_generales
        from .traduccion import Traductor

        return cls(
            ajustes,
            PubMed(ajustes.clave_ncbi, ajustes.correo_ncbi, ajustes.segundos_cache),
            Traductor(ajustes.ruta_traductor).traducir,
            Reconocedor(ajustes.modelo_terminos),
            Embeddings(ajustes.modelo_embeddings).similitudes,
            leer_generales(),
            mesh.cargar(ajustes.ruta_mesh),
        )

    def buscar(self, afirmaciones: Sequence[str]) -> list[Resultado]:
        afirmaciones = [" ".join(a.split()) for a in afirmaciones]
        if any(not a for a in afirmaciones):
            raise ValueError("Hay una afirmación vacía")
        resultados = [Resultado(a, t) for a, t in zip(afirmaciones, self._traducir(afirmaciones), strict=True)]

        pmids = [self._consultar(r) for r in resultados]
        # Una sola descarga con los resúmenes de todas las afirmaciones de la noticia.
        try:
            articulos = self._pubmed.articulos(p for grupo in pmids for p in grupo)
        except ErrorPubMed as error:
            for r, grupo in zip(resultados, pmids):
                if grupo:
                    r.error = str(error)
            return resultados

        for r, grupo in zip(resultados, pmids):
            if grupo:
                self._ordenar(r, [articulos[p] for p in grupo if p in articulos])
        return resultados

    def _consultar(self, r: Resultado) -> tuple[str, ...]:
        candidatos = descartar(self._reconocer(r.traduccion), self._generales, self._mesh)
        r.terminos = elegir(r.traduccion, candidatos, self._similitudes, self._ajustes.terminos)
        if len(r.terminos) < 2:
            r.aviso, r.motivo = AVISO, "Se reconocieron menos de dos términos médicos"
            return ()
        try:
            r.consulta = consulta_completa(r.terminos)
            encontrado = self._pubmed.buscar(r.consulta, self._ajustes.maximo_articulos)
            ampliada = consulta_ampliada(r.terminos)
            if encontrado.total < self._ajustes.minimo_articulos and ampliada:
                r.consulta, r.ampliada = ampliada, True
                encontrado = self._pubmed.buscar(ampliada, self._ajustes.maximo_articulos)
        except ErrorPubMed as error:
            r.error = str(error)
            return ()
        r.total = encontrado.total
        if not encontrado.pmids:
            r.aviso, r.motivo = AVISO, "La búsqueda no devolvió artículos"
        return encontrado.pmids

    def _ordenar(self, r: Resultado, articulos: list[Articulo]) -> None:
        puntajes = self._similitudes(r.traduccion, [f"{a.titulo} {a.resumen}".strip() for a in articulos])
        orden = sorted(zip(articulos, puntajes), key=lambda par: -par[1])
        minima = self._ajustes.similitud_minima
        r.articulos = [ArticuloOrdenado(a, s) for a, s in orden if minima is None or s >= minima]
        if not r.articulos:
            r.aviso, r.motivo = AVISO, "Ningún artículo alcanzó la similitud mínima"
