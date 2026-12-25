import json

import pytest

from mednews import cli
from mednews.buscador import AVISO, Buscador
from mednews.config import Ajustes
from mednews.pubmed import Articulo, ErrorPubMed, ResultadoBusqueda


class PubMedFalso:
    def __init__(self, busquedas, falla_descarga=False):
        self.busquedas, self.falla_descarga = busquedas, falla_descarga
        self.consultas, self.descargas = [], []

    def buscar(self, consulta, maximo):
        self.consultas.append(consulta)
        total, *pmids = self.busquedas.get(consulta, (0,))
        if total == "falla":
            raise ErrorPubMed("PubMed no respondió")
        return ResultadoBusqueda(total, tuple(pmids))

    def articulos(self, pmids):
        self.descargas.append(list(pmids))
        if self.falla_descarga:
            raise ErrorPubMed("PubMed no respondió")
        return {p: Articulo(p, f"titulo {p}", "", "Revista", "2026") for p in self.descargas[-1]}


def similitudes(_, textos):
    """Los términos valen por orden; los artículos, por su número: «titulo 7» vale 0,7."""
    return [int(t.split()[1]) / 10 if t.startswith("titulo") else 1 - i / 100 for i, t in enumerate(textos)]


def buscador(pubmed, **ajustes):
    return Buscador(Ajustes(**ajustes), pubmed, list, lambda t: t.split("+"), similitudes, {"risk"}, {"peru"})


def test_ordena_por_similitud():
    pubmed = PubMedFalso({"aa AND bb AND cc": (30, "2", "9", "5")})
    [r] = buscador(pubmed).buscar(["aa+bb+risk+peru+cc"])
    assert [o.articulo.pmid for o in r.articulos] == ["9", "5", "2"]
    assert (r.total, r.ampliada, r.aviso, r.error) == (30, False, "", "")


def test_con_pocos_articulos_acepta_dos_de_tres_terminos():
    ampliada = "(aa AND bb) OR (aa AND cc) OR (bb AND cc)"
    pubmed = PubMedFalso({"aa AND bb AND cc": (9, "1"), ampliada: (40, "1", "2")})
    [r] = buscador(pubmed).buscar(["aa+bb+cc"])
    assert (r.consulta, r.ampliada, r.total, len(r.articulos)) == (ampliada, True, 40, 2)


def test_con_diez_articulos_no_amplia():
    pubmed = PubMedFalso({"aa AND bb AND cc": (10, "1")})
    buscador(pubmed).buscar(["aa+bb+cc"])
    assert len(pubmed.consultas) == 1


def test_con_dos_terminos_no_hay_segunda_busqueda():
    pubmed = PubMedFalso({"aa AND bb": (1, "1")})
    [r] = buscador(pubmed).buscar(["aa+bb"])
    assert pubmed.consultas == ["aa AND bb"] and len(r.articulos) == 1


def test_varias_afirmaciones_comparten_una_descarga():
    pubmed = PubMedFalso({"aa AND bb": (20, "1", "2"), "cc AND dd": (20, "2", "3")})
    primera, segunda = buscador(pubmed).buscar(["aa+bb", "cc+dd"])
    assert pubmed.descargas == [["1", "2", "2", "3"]]
    assert [o.articulo.pmid for o in primera.articulos] == ["2", "1"]
    assert [o.articulo.pmid for o in segunda.articulos] == ["3", "2"]


@pytest.mark.parametrize(("afirmacion", "ajustes", "motivo"), [
    ("aa+risk", {}, "menos de dos términos"),
    ("aa+zz", {}, "no devolvió artículos"),
    ("aa+bb", {"similitud_minima": .5}, "similitud mínima"),
])
def test_los_tres_casos_del_aviso(afirmacion, ajustes, motivo):
    [r] = buscador(PubMedFalso({"aa AND bb": (20, "1", "2")}), **ajustes).buscar([afirmacion])
    assert r.aviso == AVISO and motivo in r.motivo and not r.articulos and not r.error


def test_si_falla_pubmed_no_dice_que_falta_evidencia():
    pubmed = PubMedFalso({"aa AND bb": ("falla",), "cc AND dd": (20, "3")})
    mala, buena = buscador(pubmed).buscar(["aa+bb", "cc+dd"])
    assert mala.error and not mala.aviso
    assert buena.articulos and not buena.error


def test_si_falla_la_descarga_no_dice_que_falta_evidencia():
    [r] = buscador(PubMedFalso({"aa AND bb": (20, "1")}, falla_descarga=True)).buscar(["aa+bb"])
    assert r.error and not r.aviso and not r.articulos


def test_rechaza_una_afirmacion_vacia():
    with pytest.raises(ValueError, match="vacía"):
        buscador(PubMedFalso({})).buscar(["  "])


def test_la_clave_sale_del_entorno_y_no_se_muestra(monkeypatch):
    monkeypatch.setenv("NCBI_API_KEY", "secreta")
    ajustes = Ajustes.desde_entorno()
    assert ajustes.clave_ncbi == "secreta" and "secreta" not in repr(ajustes)


def test_la_terminal_entrega_json(monkeypatch, capsys):
    falso = buscador(PubMedFalso({"aa AND bb": (20, "1", "9")}))
    monkeypatch.setattr(cli.Buscador, "desde_ajustes", lambda _: falso)
    assert cli.main(["buscar", "aa+bb", "--json", "--articulos", "1"]) == 0
    [r] = json.loads(capsys.readouterr().out)
    assert [a["pmid"] for a in r["articulos"]] == ["9"]


def test_la_terminal_aclara_que_el_aviso_no_es_un_veredicto(monkeypatch, capsys):
    monkeypatch.setattr(cli.Buscador, "desde_ajustes", lambda _: buscador(PubMedFalso({})))
    cli.main(["buscar", "aa+bb"])
    assert "No significa que la afirmación sea falsa" in capsys.readouterr().out
