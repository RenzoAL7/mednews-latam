"""Valores que se pueden cambiar sin tocar el código.

Los marcados como provisionales todavía no se han validado con el corpus.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Ajustes:
    # Búsqueda
    terminos: int = 3
    minimo_articulos: int = 10  # provisional: con menos, se aceptan dos de tres términos
    maximo_articulos: int = 50  # provisional: artículos que se piden por afirmación
    similitud_minima: float | None = None  # por definir: sin valor, no se descarta ningún artículo

    # Modelos
    traductor: str = "facebook/nllb-200-distilled-600M"
    modelo_terminos: str = "en_core_sci_sm"
    modelo_embeddings: str = "sentence-transformers/paraphrase-multilingual-mpnet-base-v2"  # provisional

    # PubMed. La clave y el correo salen de variables de entorno y nunca se escriben en el repositorio.
    clave_ncbi: str | None = field(default=None, repr=False)
    correo_ncbi: str | None = field(default=None, repr=False)
    segundos_cache: int = 24 * 60 * 60  # provisional

    # Carpeta con lo que crea `mednews preparar`: MeSH y el traductor cuantizado
    datos: Path = Path("datos")

    @property
    def ruta_mesh(self) -> Path:
        return self.datos / "mesh.json"

    @property
    def ruta_traductor(self) -> Path:
        return self.datos / "nllb-200-600M-int8"

    @classmethod
    def desde_entorno(cls) -> "Ajustes":
        cambios: dict[str, object] = {}
        for variable, campo in (
            ("NCBI_API_KEY", "clave_ncbi"),
            ("NCBI_EMAIL", "correo_ncbi"),
            ("MEDNEWS_TRADUCTOR", "traductor"),
            ("MEDNEWS_EMBEDDINGS", "modelo_embeddings"),
        ):
            valor = os.environ.get(variable, "").strip()
            if valor:
                cambios[campo] = valor
        if datos := os.environ.get("MEDNEWS_DATOS", "").strip():
            cambios["datos"] = Path(datos)
        return cls(**cambios)  # type: ignore[arg-type]
