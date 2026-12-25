"""Cliente de PubMed (E-utilities) que respeta los límites de NCBI.

- Todas las solicitudes pasan por un mismo turno. El límite es de 3 por segundo sin clave y 10 con clave.
- Las búsquedas y los artículos se guardan por un tiempo para no repetirlos.
- Los resúmenes se piden juntos y en formato MEDLINE, que pesa menos que XML.
"""

from __future__ import annotations

import http.client
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict
from collections.abc import Callable, Iterable
from dataclasses import dataclass

BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
HERRAMIENTA = "mednews-latam"
POR_DESCARGA = 200  # máximo de artículos en una solicitud
# Al ir justo a 3 por segundo, PubMed rechazó 5 de 29 solicitudes; con este margen, ninguna de 48 (24/12/2026).
MARGEN = 1.5


class ErrorPubMed(RuntimeError):
    """PubMed no respondió bien después de varios intentos."""


@dataclass(frozen=True)
class Articulo:
    pmid: str
    titulo: str
    resumen: str
    revista: str
    anio: str

    @property
    def enlace(self) -> str:
        return f"https://pubmed.ncbi.nlm.nih.gov/{self.pmid}/"


@dataclass(frozen=True)
class ResultadoBusqueda:
    total: int
    pmids: tuple[str, ...]


class Turno:
    """Reparte las solicitudes en el tiempo, aunque lleguen de varias visitas a la vez."""

    def __init__(self, por_segundo: float, reloj: Callable[[], float] = time.monotonic,
                 dormir: Callable[[float], None] = time.sleep) -> None:
        self._intervalo = 1 / por_segundo
        self._reloj, self._dormir = reloj, dormir
        self._candado = threading.Lock()
        self._siguiente = float("-inf")

    def esperar(self) -> None:
        with self._candado:
            ahora = self._reloj()
            inicio = max(ahora, self._siguiente)
            self._siguiente = inicio + self._intervalo
        if inicio > ahora:
            self._dormir(inicio - ahora)

    def pausar(self, segundos: float) -> None:
        """Retrasa a todos: se usa cuando NCBI avisa que se superó el límite."""
        with self._candado:
            self._siguiente = max(self._siguiente, self._reloj() + segundos)


class Cache:
    """Guarda valores por un tiempo, con un máximo de entradas."""

    def __init__(self, segundos: float, maximo: int = 5000, reloj: Callable[[], float] = time.monotonic) -> None:
        self._segundos, self._maximo, self._reloj = segundos, maximo, reloj
        self._datos: OrderedDict[object, tuple[float, object]] = OrderedDict()
        self._candado = threading.Lock()

    def leer(self, llave: object) -> object | None:
        with self._candado:
            guardado = self._datos.get(llave)
            if guardado is None:
                return None
            if self._reloj() >= guardado[0]:
                del self._datos[llave]
                return None
            return guardado[1]

    def guardar(self, llave: object, valor: object) -> None:
        with self._candado:
            self._datos[llave] = (self._reloj() + self._segundos, valor)
            self._datos.move_to_end(llave)
            while len(self._datos) > self._maximo:
                self._datos.popitem(last=False)


def _abrir(url: str, datos: bytes, espera: float) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, data=datos), timeout=espera) as respuesta:
        return respuesta.read()


class PubMed:
    def __init__(self, clave: str | None = None, correo: str | None = None, segundos_cache: float = 86400,
                 intentos: int = 4, espera: float = 20,
                 abrir: Callable[[str, bytes, float], bytes] = _abrir, turno: Turno | None = None,
                 dormir: Callable[[float], None] = time.sleep) -> None:
        self._clave, self._correo = clave, correo
        self._intentos, self._espera = intentos, espera
        self._abrir, self._dormir = abrir, dormir
        self._turno = turno or Turno((10 if clave else 3) / MARGEN)
        self._busquedas = Cache(segundos_cache)
        self._articulos = Cache(segundos_cache)
        self.solicitudes = 0

    def buscar(self, consulta: str, maximo: int) -> ResultadoBusqueda:
        """Devuelve cuántos artículos hay y los identificadores de los primeros, por relevancia."""
        llave = (consulta, maximo)
        if (guardado := self._busquedas.leer(llave)) is not None:
            return guardado  # type: ignore[return-value]

        def leer(cuerpo: bytes) -> ResultadoBusqueda:
            datos = json.loads(cuerpo)
            if "error" in datos:
                raise _LimiteSuperado(datos["error"])
            resultado = datos["esearchresult"]
            if "ERROR" in resultado:
                # Suele ser pasajero (por ejemplo, «Search Backend failed»), así que se reintenta.
                raise ValueError(resultado["ERROR"])
            return ResultadoBusqueda(int(resultado["count"]), tuple(resultado["idlist"]))

        resultado = self._pedir("esearch.fcgi", leer, term=consulta, retmax=maximo, retmode="json", sort="relevance")
        self._busquedas.guardar(llave, resultado)
        return resultado

    def articulos(self, pmids: Iterable[str]) -> dict[str, Articulo]:
        """Trae juntos los artículos que todavía no están guardados."""
        encontrados: dict[str, Articulo] = {}
        faltan: list[str] = []
        for pmid in dict.fromkeys(pmids):
            guardado = self._articulos.leer(pmid)
            if guardado is None:
                faltan.append(pmid)
            else:
                encontrados[pmid] = guardado  # type: ignore[assignment]
        for i in range(0, len(faltan), POR_DESCARGA):
            grupo = faltan[i:i + POR_DESCARGA]

            def leer(cuerpo: bytes, pedidos: list[str] = grupo) -> list[Articulo]:
                leidos = leer_medline(cuerpo.decode("utf-8", errors="replace"))
                if not leidos:
                    raise ValueError(f"respuesta sin artículos para {len(pedidos)} identificadores")
                return leidos

            for articulo in self._pedir("efetch.fcgi", leer, id=",".join(grupo), rettype="medline", retmode="text"):
                self._articulos.guardar(articulo.pmid, articulo)
                encontrados[articulo.pmid] = articulo
        return encontrados

    def _pedir(self, servicio: str, leer: Callable[[bytes], object], **parametros: object):
        parametros |= {"db": "pubmed", "tool": HERRAMIENTA}
        if self._correo:
            parametros["email"] = self._correo
        if self._clave:
            parametros["api_key"] = self._clave
        # Van en el cuerpo (POST) para que la clave y el correo no queden en la dirección.
        datos = urllib.parse.urlencode(parametros).encode()
        ultimo = ""
        for intento in range(self._intentos):
            if intento:
                self._dormir(2 ** (intento - 1))
            self._turno.esperar()
            self.solicitudes += 1
            try:
                return leer(self._abrir(BASE + servicio, datos, self._espera))
            except _LimiteSuperado:
                ultimo = "se superó el límite de solicitudes"
                self._turno.pausar(1)
            except urllib.error.HTTPError as error:
                ultimo = f"HTTP {error.code}"
                if error.code == 429:
                    self._turno.pausar(1)
                elif error.code < 500:
                    raise ErrorPubMed(f"PubMed rechazó la solicitud a {servicio}: {ultimo}") from None
            except (OSError, http.client.HTTPException, ValueError, KeyError) as error:
                # Conexión cortada, tiempo agotado o respuesta incompleta.
                ultimo = str(error) or type(error).__name__
        raise ErrorPubMed(f"PubMed no respondió bien a {servicio} en {self._intentos} intentos ({ultimo})")


class _LimiteSuperado(Exception):
    pass


def leer_medline(texto: str) -> list[Articulo]:
    """Lee título, resumen, revista y año de una respuesta en formato MEDLINE."""
    articulos = []
    for registro in re.split(r"\n\s*\n", texto.replace("\r\n", "\n")):
        campos: dict[str, list[str]] = {}
        actual = ""
        for linea in registro.split("\n"):
            if marca := re.match(r"([A-Z]{2,4}) *- (.*)", linea):
                actual = marca[1]
                campos.setdefault(actual, []).append(marca[2].strip())
            elif actual and linea.startswith("      "):
                campos[actual][-1] += " " + linea.strip()
        if "PMID" not in campos:
            continue

        def primero(*nombres: str) -> str:
            return next((campos[n][0] for n in nombres if campos.get(n)), "")

        anio = re.search(r"\b(1[89]|20)\d\d\b", primero("DP", "DEP"))
        articulos.append(Articulo(
            pmid=primero("PMID"), titulo=primero("TI", "BTI", "TT"), resumen=primero("AB"),
            revista=primero("JT", "TA"), anio=anio[0] if anio else "",
        ))
    return articulos
