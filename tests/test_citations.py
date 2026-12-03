"""Tests du garde-fou de citations (sans LLM ni réseau)."""

from agent.citations import construire_fiche
from agent.schemas import SortieLLM, SourceChoisie

DOCS = [{"id": "doc-1", "fichier": "docs/en/docs/tutorial/request-files.md",
         "section": "Request Files", "url": "https://fastapi.tiangolo.com/tutorial/request-files/",
         "texte": "..."}]
ISSUES = [{"id": "issue-42", "numero": 42, "titre": "Upload bug",
           "url": "https://github.com/fastapi/fastapi/issues/42", "extrait": "..."}]


def sortie(docs_ids, issues_ids) -> SortieLLM:
    return SortieLLM(
        categorie="bug", justification_categorie="x", informations_manquantes=["version_fastapi"],
        passages_documentation=[SourceChoisie(id=i, raison="r") for i in docs_ids],
        issues_similaires=[SourceChoisie(id=i, raison="r") for i in issues_ids],
        resume="x")


def test_citations_valides_conservees_avec_metadonnees_des_outils():
    fiche = construire_fiche(sortie(["doc-1"], ["issue-42"]), DOCS, ISSUES)
    assert fiche.passages_documentation[0].url == DOCS[0]["url"]
    assert fiche.issues_similaires[0].numero == 42
    assert fiche.citations_rejetees == []


def test_citation_inventee_supprimee():
    fiche = construire_fiche(sortie(["doc-999"], ["issue-7"]), DOCS, ISSUES)
    assert fiche.passages_documentation == [] and fiche.issues_similaires == []
    assert fiche.citations_rejetees == ["doc-999", "issue-7"]


def test_doublons_supprimes():
    fiche = construire_fiche(sortie(["doc-1", "doc-1"], []), DOCS, ISSUES)
    assert len(fiche.passages_documentation) == 1

def test_infos_non_pertinentes_pour_la_categorie_supprimees():
    s = sortie([], [])
    s.categorie = "question"
    s.informations_manquantes = ["version_fastapi", "code_reproductible", "environnement"]
    assert construire_fiche(s, DOCS, ISSUES).informations_manquantes == ["code_reproductible"]
