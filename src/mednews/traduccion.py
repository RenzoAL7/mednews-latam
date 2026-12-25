"""Traducción de afirmaciones al inglés, con las siglas y los nombres regionales ya resueltos."""

from __future__ import annotations

import csv
import re
import threading
from collections.abc import Sequence
from importlib import resources
from pathlib import Path


def leer_glosario() -> list[tuple[str, str]]:
    texto = resources.files("mednews").joinpath("data/glosario.csv").read_text(encoding="utf-8")
    filas = [(f["original"], f["reemplazo"]) for f in csv.DictReader(texto.splitlines())]
    return sorted(filas, key=lambda f: -len(f[0]))  # primero los nombres más largos


def aplicar_glosario(afirmacion: str, glosario: Sequence[tuple[str, str]]) -> str:
    """Escribe completas las siglas y los nombres regionales.

    Las siglas exigen mayúsculas, para no confundir «ELA» con otra palabra. Si la afirmación ya trae el nombre
    completo, no se repite.
    """
    for original, reemplazo in glosario:
        if reemplazo.lower() in afirmacion.lower():
            continue
        modo = 0 if original.isupper() else re.IGNORECASE
        afirmacion = re.sub(rf"(?<!\w){re.escape(original)}(?!\w)", lambda _: reemplazo, afirmacion, flags=modo)
    return afirmacion


class Traductor:
    """NLLB-200 del español al inglés, cuantizado a 8 bits para que responda rápido sin GPU.

    El modelo se crea una vez con `mednews preparar` y se carga al traducir por primera vez.
    """

    def __init__(self, ruta: Path, hilos: int = 0) -> None:
        self._ruta, self._hilos = ruta, hilos
        self._glosario = leer_glosario()
        self._cargado = None
        self._candado = threading.Lock()

    def _cargar(self):
        with self._candado:
            if self._cargado is None:
                if not (self._ruta / "model.bin").exists():
                    raise FileNotFoundError(f"Falta el traductor en {self._ruta}. Créalo una vez con: mednews preparar")
                import ctranslate2
                from transformers import AutoTokenizer

                tokenizador = AutoTokenizer.from_pretrained(str(self._ruta), src_lang="spa_Latn")
                modelo = ctranslate2.Translator(str(self._ruta), device="auto", compute_type="int8",
                                                intra_threads=self._hilos)
                self._cargado = tokenizador, modelo
        return self._cargado

    def traducir(self, afirmaciones: Sequence[str]) -> list[str]:
        if not afirmaciones:
            return []
        tokenizador, modelo = self._cargar()
        textos = [aplicar_glosario(a, self._glosario) for a in afirmaciones]
        entradas = [tokenizador.convert_ids_to_tokens(tokenizador(t, truncation=True, max_length=512)["input_ids"])
                    for t in textos]
        salidas = modelo.translate_batch(entradas, target_prefix=[["eng_Latn"]] * len(entradas), beam_size=4,
                                         max_decoding_length=200)
        # La primera pieza es el código del idioma.
        return [tokenizador.decode(tokenizador.convert_tokens_to_ids(s.hypotheses[0][1:]), skip_special_tokens=True)
                for s in salidas]


def preparar(origen: str, ruta: Path) -> None:
    """Descarga el traductor, lo cuantiza a 8 bits y lo guarda en `ruta`."""
    from ctranslate2.converters import TransformersConverter
    from transformers import AutoTokenizer

    ruta.parent.mkdir(parents=True, exist_ok=True)
    TransformersConverter(origen).convert(str(ruta), quantization="int8", force=True)
    AutoTokenizer.from_pretrained(origen, src_lang="spa_Latn").save_pretrained(str(ruta))
