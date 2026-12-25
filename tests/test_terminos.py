import pytest

from mednews.terminos import (consulta_ampliada, consulta_completa, descartar, elegir, leer_generales, limpiar)
from mednews.traduccion import Traductor, aplicar_glosario, leer_glosario


def test_descarta_cifras_lugares_instituciones_y_generales():
    terminos = ["Semaglutide", "associated with", "risk", "Peru", "126", "National Example Hospital",
                "out-of-hospital care", "type 2 diabetes", "semaglutide", "tooth decay"]
    assert descartar(terminos, leer_generales(), {"peru"}) == [
        "semaglutide", "out-of-hospital care", "type 2 diabetes", "tooth decay"]


def test_descarta_nombres_de_mesh_con_signos():
    assert descartar(["Bosnia & Herzegovina"], set(), {"bosnia & herzegovina"}) == []


@pytest.mark.parametrize(("entrada", "salida"), [
    ('"heart" AND (attack)', "heart attack"), ("cancer[MeSH Terms]", "cancer mesh terms"),
    ("children's", "children"), ("beta-amyloid", "beta-amyloid"), ("COVID-19", "covid-19"), ("NOT", ""),
])
def test_limpia_lo_que_pubmed_leeria_como_instrucciones(entrada, salida):
    assert limpiar(entrada) == salida


def test_elige_los_mas_parecidos_en_orden():
    puntajes = {"a": .1, "b": .9, "c": .5, "d": .7}
    assert elegir("x", list("abcd"), lambda _, t: [puntajes[i] for i in t], 3) == ["b", "d", "c"]


def test_consultas():
    assert consulta_completa(["a", "b", "c"]) == "a AND b AND c"
    assert consulta_ampliada(["a", "b", "c"]) == "(a AND b) OR (a AND c) OR (b AND c)"
    assert consulta_ampliada(["a", "b"]) is None


@pytest.mark.parametrize(("entrada", "salida"), [
    ("El VSR afecta a bebés.", "El virus sincitial respiratorio afecta a bebés."),
    ("El virus sincitial respiratorio (VSR) afecta a bebés.", "El virus sincitial respiratorio (VSR) afecta a bebés."),
    ("Ella y ela no son siglas.", "Ella y ela no son siglas."),
    ("La Chikunguña causa dolor.", "La chikungunya causa dolor."),
    ("El gusano barrenador del ganado llegó.", "El Cochliomyia hominivorax llegó."),
])
def test_glosario(entrada, salida):
    assert aplicar_glosario(entrada, leer_glosario()) == salida


def test_avisa_como_crear_el_traductor(tmp_path):
    with pytest.raises(FileNotFoundError, match="mednews preparar"):
        Traductor(tmp_path).traducir(["hola"])
