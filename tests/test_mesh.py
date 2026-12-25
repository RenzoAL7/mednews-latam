import gzip
import io

import pytest

from mednews import mesh


def registro(numero, *nombres):
    terminos = "".join(f"<Term><String>{n}</String></Term>" for n in nombres)
    return (f"<DescriptorRecord><ConceptList><Concept><TermList>{terminos}</TermList></Concept></ConceptList>"
            f"<TreeNumberList><TreeNumber>{numero}</TreeNumber></TreeNumberList></DescriptorRecord>")


XML = ("<DescriptorRecordSet>" + registro("Z01.107", "Peru") + registro("N03.540.514", "World Health Organization", "WHO")
       + registro("C18.452", "Diabetes Mellitus") + registro("N03.219", "Economics") + "</DescriptorRecordSet>").encode()


class Respuesta(io.BytesIO):
    def __init__(self, datos, tipo):
        super().__init__(datos)
        self.headers = {"Content-Type": tipo}


def test_guarda_solo_lugares_y_organizaciones(tmp_path, monkeypatch):
    monkeypatch.setattr(mesh.urllib.request, "urlopen", lambda *a, **k: Respuesta(gzip.compress(XML), "application/gzip"))
    ruta = tmp_path / "datos" / "mesh.json"
    assert mesh.descargar(ruta, "https://ejemplo/desc.gz") == 3
    assert mesh.cargar(ruta) == {"peru", "world health organization", "who"}


def test_rechaza_una_pagina_web(tmp_path, monkeypatch):
    monkeypatch.setattr(mesh.urllib.request, "urlopen", lambda *a, **k: Respuesta(b"<html>", "text/html"))
    with pytest.raises(RuntimeError, match="página web"):
        mesh.descargar(tmp_path / "mesh.json", "https://ejemplo/desc.gz")
    assert not (tmp_path / "mesh.json").exists()


def test_avisa_como_crear_el_archivo(tmp_path):
    with pytest.raises(FileNotFoundError, match="mednews preparar"):
        mesh.cargar(tmp_path / "no_existe.json")
