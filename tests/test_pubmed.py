import http.client
import io
import json
import urllib.error
import urllib.parse

import pytest

from mednews.pubmed import Cache, ErrorPubMed, PubMed, Turno, leer_medline

MEDLINE = """
PMID- 111
DP  - 2024 Jul 3
TI  - Un titulo que ocupa
      dos lineas.
AB  - Primera parte del resumen
      y segunda parte.
JT  - Revista de prueba
TA  - Rev prueba

PMID- 222
DP  - 2019
TI  - Articulo sin resumen.
TA  - Otra rev
"""


class Reloj:
    def __init__(self):
        self.ahora = 0.0

    def __call__(self):
        return self.ahora

    def dormir(self, segundos):
        self.ahora += segundos


class Servidor:
    """Responde en orden lo que se le indique y guarda lo que le piden."""

    def __init__(self, *respuestas):
        self.respuestas, self.pedidos = list(respuestas), []

    def __call__(self, url, datos, espera):
        self.pedidos.append((url, dict(urllib.parse.parse_qsl(datos.decode()))))
        respuesta = self.respuestas.pop(0)
        if isinstance(respuesta, Exception):
            raise respuesta
        return respuesta


def busqueda(total, *pmids):
    return json.dumps({"esearchresult": {"count": str(total), "idlist": list(pmids)}}).encode()


def http_error(codigo):
    return urllib.error.HTTPError("https://ejemplo", codigo, "", {}, io.BytesIO())


def cliente(servidor, **opciones):
    reloj = Reloj()
    turno = Turno(10 if opciones.get("clave") else 3, reloj, reloj.dormir)
    return PubMed(abrir=servidor, turno=turno, dormir=reloj.dormir, **opciones), reloj


@pytest.mark.parametrize("por_segundo", [3, 10])
def test_turno_no_supera_el_limite_en_ningun_segundo(por_segundo):
    reloj = Reloj()
    turno = Turno(por_segundo, reloj, reloj.dormir)
    momentos = []
    for _ in range(35):
        turno.esperar()
        momentos.append(reloj.ahora)
    for inicio in momentos:
        assert sum(inicio <= m < inicio + 1 - 1e-9 for m in momentos) <= por_segundo


def test_turno_reparte_a_quienes_llegan_a_la_vez():
    esperas = []
    turno = Turno(3, lambda: 0.0, esperas.append)
    for _ in range(4):
        turno.esperar()
    assert esperas == pytest.approx([1 / 3, 2 / 3, 1])


def test_deja_margen_bajo_el_limite_sin_clave_y_con_clave():
    assert PubMed()._turno._intervalo == pytest.approx(1 / 2)
    assert PubMed(clave="x")._turno._intervalo == pytest.approx(3 / 20)


def test_cache_vence_y_respeta_el_maximo():
    reloj = Reloj()
    cache = Cache(10, maximo=2, reloj=reloj)
    for llave in "abc":
        cache.guardar(llave, llave.upper())
    assert [cache.leer(l) for l in "abc"] == [None, "B", "C"]
    reloj.ahora = 10
    assert cache.leer("c") is None


def test_una_busqueda_repetida_no_gasta_otra_solicitud():
    servidor = Servidor(busqueda(2, "1", "2"))
    pubmed, _ = cliente(servidor)
    assert pubmed.buscar("a AND b", 50) == pubmed.buscar("a AND b", 50)
    assert pubmed.solicitudes == len(servidor.pedidos) == 1


def test_se_identifica_y_manda_la_clave_fuera_de_la_direccion():
    servidor = Servidor(busqueda(0))
    pubmed, _ = cliente(servidor, clave="secreta", correo="equipo@ejemplo.org")
    pubmed.buscar("a AND b", 50)
    url, parametros = servidor.pedidos[0]
    assert "secreta" not in url and "ejemplo.org" not in url
    assert parametros["tool"] == "mednews-latam"
    assert (parametros["api_key"], parametros["email"]) == ("secreta", "equipo@ejemplo.org")


def test_sin_clave_ni_correo_no_los_envia():
    servidor = Servidor(busqueda(0))
    cliente(servidor)[0].buscar("a AND b", 50)
    assert not {"api_key", "email"} & servidor.pedidos[0][1].keys()


@pytest.mark.parametrize("falla", [
    http_error(500), http_error(429), TimeoutError(), http.client.IncompleteRead(b"x"), b"no es json",
    b'{"error":"API rate limit exceeded","count":"11"}',
    b'{"esearchresult":{"ERROR":"Search Backend failed"}}',
])
def test_reintenta_las_fallas_pasajeras(falla):
    servidor = Servidor(falla, busqueda(1, "7"))
    pubmed, _ = cliente(servidor)
    assert pubmed.buscar("a AND b", 50).pmids == ("7",)
    assert pubmed.solicitudes == 2


def test_al_superar_el_limite_todos_esperan_un_segundo():
    servidor = Servidor(http_error(429), busqueda(1, "7"))
    pubmed, reloj = cliente(servidor)
    pubmed.buscar("a AND b", 50)
    assert reloj.ahora >= 1


def test_no_insiste_si_la_consulta_esta_mal():
    servidor = Servidor(http_error(400))
    pubmed, _ = cliente(servidor)
    with pytest.raises(ErrorPubMed, match="HTTP 400"):
        pubmed.buscar("a AND b", 50)
    assert pubmed.solicitudes == 1


def test_se_rinde_sin_mostrar_la_clave_y_no_guarda_la_falla():
    servidor = Servidor(*[http_error(503)] * 4, busqueda(1, "7"))
    pubmed, _ = cliente(servidor, clave="secreta")
    with pytest.raises(ErrorPubMed) as error:
        pubmed.buscar("a AND b", 50)
    assert "secreta" not in str(error.value)
    assert pubmed.buscar("a AND b", 50).total == 1


def test_lee_medline():
    uno, dos = leer_medline(MEDLINE)
    assert (uno.pmid, uno.titulo, uno.anio) == ("111", "Un titulo que ocupa dos lineas.", "2024")
    assert uno.resumen == "Primera parte del resumen y segunda parte."
    assert uno.revista == "Revista de prueba"
    assert uno.enlace == "https://pubmed.ncbi.nlm.nih.gov/111/"
    assert (dos.resumen, dos.revista, dos.anio) == ("", "Otra rev", "2019")


def test_articulos_pide_juntos_solo_los_que_faltan():
    servidor = Servidor(MEDLINE.encode(), b"PMID- 333\nTI  - Nuevo.\n")
    pubmed, _ = cliente(servidor)
    assert set(pubmed.articulos(["111", "222", "111"])) == {"111", "222"}
    assert set(pubmed.articulos(["222", "333"])) == {"222", "333"}
    assert [p["id"] for _, p in servidor.pedidos] == ["111,222", "333"]
    assert servidor.pedidos[0][1]["rettype"] == "medline"


def test_articulos_divide_las_descargas_grandes():
    servidor = Servidor(*[b"PMID- 1\nTI  - Uno.\n"] * 2)
    pubmed, _ = cliente(servidor)
    pubmed.articulos(str(i) for i in range(201))
    assert [len(p["id"].split(",")) for _, p in servidor.pedidos] == [200, 1]


def test_sin_articulos_no_hay_solicitud():
    servidor = Servidor()
    assert cliente(servidor)[0].articulos([]) == {}
