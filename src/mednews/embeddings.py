"""Similitud coseno entre textos, para elegir los términos y para ordenar los artículos."""

from __future__ import annotations

import threading
from collections.abc import Sequence


class Embeddings:
    def __init__(self, modelo: str) -> None:
        self._nombre = modelo
        self._modelo = None
        self._candado = threading.Lock()

    def similitudes(self, texto: str, otros: Sequence[str]) -> list[float]:
        """Similitud de cada texto de `otros` con `texto`, en el mismo orden."""
        if not otros:
            return []
        with self._candado:  # para que dos visitas no carguen el modelo dos veces
            if self._modelo is None:
                from sentence_transformers import SentenceTransformer

                self._modelo = SentenceTransformer(self._nombre)
        vectores = self._modelo.encode([texto, *otros], normalize_embeddings=True, show_progress_bar=False)
        return [float(s) for s in vectores[1:] @ vectores[0]]
