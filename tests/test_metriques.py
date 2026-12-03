"""Tests du calcul des métriques d'évaluation (sans LLM)."""

from evals.run_eval import calculer, verifier_seuils

DOCS = {"doc-1": {"id": "doc-1", "fichier": "a.md", "url": "https://x/a"}}
ISSUES = {"issue-9": {"id": "issue-9", "url": "https://github.com/fastapi/fastapi/issues/9"}}


def resultat(cat_attendue, infos_attendues, cat_obtenue, infos_obtenues, passages=(), similaires=()):
    return {
        "cas": {"numero": 1, "url": "u", "categorie_attendue": cat_attendue,
                "informations_manquantes_attendues": infos_attendues},
        "fiche": {"categorie": cat_obtenue, "informations_manquantes": infos_obtenues,
                  "passages_documentation": list(passages), "issues_similaires": list(similaires),
                  "citations_rejetees": []},
        "erreur": None, "duree": 1.0,
    }


def test_scores_parfaits():
    r = resultat("bug", ["version_fastapi"], "bug", ["version_fastapi"],
                 passages=[{"id": "doc-1", "fichier": "a.md", "url": "https://x/a"}])
    scores, _ = calculer([r], DOCS, ISSUES)
    assert scores["precision_categorie"] == 1.0
    assert scores["precision_infos_manquantes"] == scores["rappel_infos_manquantes"] == 1.0
    assert scores["taux_citations_valides"] == 1.0


def test_precision_et_rappel():
    # attendu {A, B}, obtenu {A, C} -> précision 1/2, rappel 1/2
    r = resultat("bug", ["version_fastapi", "version_python"], "question",
                 ["version_fastapi", "environnement"])
    scores, details = calculer([r], DOCS, ISSUES)
    assert scores["precision_categorie"] == 0.0
    assert scores["precision_infos_manquantes"] == 0.5
    assert scores["rappel_infos_manquantes"] == 0.5
    assert details[0]["infos_en_trop"] == ["environnement"]


def test_citation_avec_mauvaise_url_invalide():
    r = resultat("bug", [], "bug", [],
                 passages=[{"id": "doc-1", "fichier": "a.md", "url": "https://faux"}])
    scores, _ = calculer([r], DOCS, ISSUES)
    assert scores["taux_citations_valides"] == 0.0
    assert any("taux_citations_valides" in e for e in verifier_seuils(scores))


def test_fuite_detectee():
    r = resultat("bug", [], "bug", [],
                 similaires=[{"id": "issue-9", "numero": 1, "url": "https://github.com/fastapi/fastapi/issues/9"}])
    scores, _ = calculer([r], DOCS, ISSUES)
    assert scores["nb_fuites"] == 1


def test_erreur_agent_comptee():
    r = resultat("bug", ["version_fastapi"], "bug", [])
    r["fiche"], r["erreur"] = None, "RateLimitError"
    scores, _ = calculer([r], DOCS, ISSUES)
    assert scores["nb_erreurs_agent"] == 1 and scores["precision_categorie"] == 0.0