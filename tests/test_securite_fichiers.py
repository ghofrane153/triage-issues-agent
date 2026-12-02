"""Tests de l'outil lire_fichier_depot : lecture normale et protection des chemins."""

import pytest

from mcp_server import retrieval


@pytest.fixture
def depot(tmp_path, monkeypatch):
    (tmp_path / "fastapi").mkdir()
    (tmp_path / "fastapi" / "routing.py").write_text("print('ok')", encoding="utf-8")
    (tmp_path.parent / "secret.env").write_text("CLE=123", encoding="utf-8")
    monkeypatch.setattr(retrieval, "DOSSIER_DEPOT", tmp_path)
    return tmp_path


def test_lecture_normale(depot):
    assert retrieval.lire_fichier_depot("fastapi/routing.py")["contenu"] == "print('ok')"


def test_sortie_du_depot_refusee(depot):
    with pytest.raises(ValueError):
        retrieval.lire_fichier_depot("../secret.env")


def test_fichier_absent(depot):
    with pytest.raises(FileNotFoundError):
        retrieval.lire_fichier_depot("fastapi/inexistant.py")