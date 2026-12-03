"""Tests des économies de tokens de l'évaluation (sans LLM ni serveur MCP) :
mesure des tokens, cache / reprise, jeux dev/test, effort de raisonnement."""

import asyncio
import json
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest

import config
from agent import prompts
from agent.graph import compter_tokens, extraire_sortie, parametres_llm
from agent.schemas import FicheTriage, SortieLLM
from evals import run_eval

SORTIE = SortieLLM(categorie="bug", justification_categorie="j", informations_manquantes=[],
                   issues_similaires=[], passages_documentation=[], resume="r")
FICHE = FicheTriage(categorie="bug", justification_categorie="j", informations_manquantes=[],
                    issues_similaires=[], passages_documentation=[], resume="r")


def cas(numero: int, split: str = "dev") -> dict:
    return {"numero": numero, "url": "u", "titre": "t", "corps": "c", "split": split,
            "categorie_attendue": "bug", "informations_manquantes_attendues": []}


# ---------- 1. Mesure des tokens ------------------------------------------------------

def test_extraire_sortie_renvoie_sortie_et_tokens():
    brut = SimpleNamespace(usage_metadata={"input_tokens": 1200, "output_tokens": 300,
                                           "total_tokens": 1500})
    sortie, tokens = extraire_sortie({"raw": brut, "parsed": SORTIE, "parsing_error": None})
    assert sortie is SORTIE
    assert tokens == {"entree": 1200, "sortie": 300, "total": 1500}


def test_extraire_sortie_leve_une_erreur_si_parsing_rate():
    with pytest.raises(ValueError):
        extraire_sortie({"raw": None, "parsed": None, "parsing_error": "JSON invalide"})


def test_compter_tokens_sans_usage_metadata():
    assert compter_tokens(SimpleNamespace()) == {"entree": 0, "sortie": 0, "total": 0}


def test_tokens_dans_les_scores():
    resultats = [{"cas": cas(1), "fiche": FICHE.model_dump(), "erreur": None, "duree": 1.0,
                  "tokens": {"entree": 900, "sortie": 100, "total": 1000}},
                 {"cas": cas(2), "fiche": FICHE.model_dump(), "erreur": None, "duree": 1.0,
                  "tokens": {"entree": 2500, "sortie": 500, "total": 3000}, "depuis_cache": True}]
    scores, details = run_eval.calculer(resultats, {}, {})
    assert scores["tokens_total"] == 4000
    assert scores["tokens_moyens_par_cas"] == 2000
    assert scores["nb_cas_depuis_cache"] == 1
    assert details[0]["tokens"]["total"] == 1000


# ---------- 2. Cache / reprise --------------------------------------------------------

def test_cle_cache_stable_et_sensible_aux_parametres(monkeypatch):
    cle = run_eval.cle_cache(1, "m", None)
    assert cle == run_eval.cle_cache(1, "m", None)        # même entrée -> même clé
    assert cle != run_eval.cle_cache(2, "m", None)        # autre issue
    assert cle != run_eval.cle_cache(1, "autre", None)    # autre modèle
    assert cle != run_eval.cle_cache(1, "m", "low")       # autre effort de raisonnement
    monkeypatch.setattr(prompts, "VERSION_PROMPT", "v-test")
    assert cle != run_eval.cle_cache(1, "m", None)        # nouvelle version de prompt
    monkeypatch.undo()
    monkeypatch.setattr(prompts, "SYSTEME", prompts.SYSTEME + " (modifié)")
    assert cle != run_eval.cle_cache(1, "m", None)        # texte du prompt modifié


def test_cache_aller_retour(tmp_path):
    assert run_eval.lire_cache("absent", tmp_path) is None
    run_eval.ecrire_cache("abc", {"fiche": {"categorie": "bug"}}, tmp_path)
    assert run_eval.lire_cache("abc", tmp_path) == {"fiche": {"categorie": "bug"}}
    (tmp_path / "casse.json").write_text("{pas du json", encoding="utf-8")
    assert run_eval.lire_cache("casse", tmp_path) is None  # fichier abîmé = relancer le cas


def faux_agent(appels: list, echoue_sur: int | None = None):
    """Remplace agent_triage : note les issues traitées, sans LLM."""
    @asynccontextmanager
    async def fabrique(modele, reasoning_effort=None):
        async def trier(titre, corps, avec_tokens=False):
            appels.append(titre)
            if titre == f"t{echoue_sur}":
                raise RuntimeError("Error code: 429 - Rate limit reached ... tokens per day (TPD)")
            return FICHE, {"entree": 10, "sortie": 5, "total": 15}
        yield trier
    return fabrique


def test_reprise_depuis_le_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(run_eval, "DOSSIER_CACHE", tmp_path)
    liste = [dict(cas(n), titre=f"t{n}") for n in (1, 2, 3)]

    # 1er lancement : quota épuisé sur le cas 2 -> le cas 1 est en cache
    appels = []
    monkeypatch.setattr(run_eval, "agent_triage", faux_agent(appels, echoue_sur=2))
    with pytest.raises(run_eval.QuotaEpuise):
        asyncio.run(run_eval.executer(liste, 0, "m"))
    assert appels == ["t1", "t2"]

    # 2e lancement : reprend aux cas 2 et 3, sans rappeler le LLM pour le cas 1
    appels = []
    monkeypatch.setattr(run_eval, "agent_triage", faux_agent(appels))
    resultats = asyncio.run(run_eval.executer(liste, 0, "m"))
    assert appels == ["t2", "t3"]
    assert [r["cas"]["numero"] for r in resultats] == [1, 2, 3]  # ordre du dataset
    assert [r["depuis_cache"] for r in resultats] == [True, False, False]
    assert resultats[0]["tokens"]["total"] == 15  # tokens relus depuis le cache

    # --sans-cache : tout est relancé
    appels = []
    monkeypatch.setattr(run_eval, "agent_triage", faux_agent(appels))
    asyncio.run(run_eval.executer(liste, 0, "m", utiliser_cache=False))
    assert appels == ["t1", "t2", "t3"]


def test_erreur_non_mise_en_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(run_eval, "DOSSIER_CACHE", tmp_path)

    @asynccontextmanager
    async def agent_en_panne(modele, reasoning_effort=None):
        async def trier(titre, corps, avec_tokens=False):
            raise RuntimeError("sortie invalide")
        yield trier

    monkeypatch.setattr(run_eval, "agent_triage", agent_en_panne)
    resultats = asyncio.run(run_eval.executer([cas(1)], 0, "m"))
    assert resultats[0]["erreur"] and not list(tmp_path.iterdir())


# ---------- 3. Jeux dev / test --------------------------------------------------------

def test_filtrer_split():
    liste = [cas(1, "dev"), cas(2, "test"), cas(3, "dev")]
    assert [c["numero"] for c in run_eval.filtrer_split(liste, "dev")] == [1, 3]
    assert [c["numero"] for c in run_eval.filtrer_split(liste, "test")] == [2]
    assert len(run_eval.filtrer_split(liste, "tout")) == 3
    with pytest.raises(ValueError):
        run_eval.filtrer_split(liste, "valid")


def test_dataset_a_un_split_pour_chaque_cas():
    dataset = json.loads((config.DOSSIER_EVALS / "dataset.json").read_text(encoding="utf-8"))
    assert all(c.get("split") in ("dev", "test") for c in dataset)
    assert [c["split"] for c in dataset[:config.NB_CAS_DEV]] == ["dev"] * config.NB_CAS_DEV
    assert all(c["split"] == "test" for c in dataset[config.NB_CAS_DEV:])


# ---------- 4. Effort de raisonnement --------------------------------------------------

def test_reasoning_effort_absent_si_none(monkeypatch):
    monkeypatch.setattr(config, "REASONING_EFFORT", None)
    assert "reasoning_effort" not in parametres_llm("m")
    assert parametres_llm("m", "low")["reasoning_effort"] == "low"


def test_reasoning_effort_par_defaut_depuis_config(monkeypatch):
    monkeypatch.setattr(config, "REASONING_EFFORT", "medium")
    assert parametres_llm("m")["reasoning_effort"] == "medium"


def test_rapport_de_reference():
    principal = config.MODELE_PRINCIPAL
    assert run_eval.est_reference(principal, "dev", None, config.REASONING_EFFORT)
    assert not run_eval.est_reference(principal, "test", None, config.REASONING_EFFORT)
    assert not run_eval.est_reference(principal, "dev", 5, config.REASONING_EFFORT)
    assert not run_eval.est_reference("autre", "dev", None, config.REASONING_EFFORT)


def test_delai_attente_arrondi():
    erreur = Exception("Rate limit reached... Please try again in 24m41.759999999s. Need more")
    assert run_eval.delai_attente(erreur) == "24m42s"
    assert run_eval.delai_attente(Exception("rien")) == "quelques heures"
