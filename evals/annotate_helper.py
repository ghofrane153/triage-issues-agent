"""Étape 6 : aide à l'annotation du jeu de test.

Trois commandes :

1) preparer : choisit 30 issues variées et pré-remplit un fichier à corriger.
   uv run python -m evals.annotate_helper preparer
   - un petit LLM (config.MODELE_LEGER) SUGGÈRE une catégorie pour chaque issue,
     uniquement pour choisir un échantillon équilibré (pas seulement des bugs) ;
   - des règles simples (regex) détectent ce qui est présent dans l'issue
     (code, traceback, versions…) pour pré-remplir les informations manquantes ;
   - résultat : evals/a_annoter.json, que TU corriges à la main.

2) completer [N] : ajoute N bugs INCOMPLETS (défaut 15) à la fin de a_annoter.json,
   sans toucher aux cas déjà annotés. Sert à avoir assez d'informations manquantes
   attendues pour que la précision / le rappel soient stables.
   uv run python -m evals.annotate_helper completer 15

3) finaliser : vérifie tes annotations et produit evals/dataset.json.
   uv run python -m evals.annotate_helper finaliser

⚠ Les suggestions ne sont que des suggestions : c'est TON jugement qui fait foi.
"""

import json
import random
import re
import sys
import time
from collections import Counter
from typing import get_args

from pydantic import BaseModel

import config
from agent.schemas import Categorie, InfoManquante

FICHIER_A_ANNOTER = config.DOSSIER_EVALS / "a_annoter.json"
FICHIER_DATASET = config.DOSSIER_EVALS / "dataset.json"
CACHE_SUGGESTIONS = config.DOSSIER_EVALS / "results" / "suggestions_categories.json"

CATEGORIES = set(get_args(Categorie))
INFOS = set(get_args(InfoManquante))
# Répartition visée (30 au total) ; s'il manque des issues d'un type, on complète avec des bugs
QUOTAS = {"bug": 12, "question": 6, "feature_request": 6, "documentation": 4, "autre": 2}
GRAINE = 42  # tirage aléatoire reproductible
# Modèles essayés si MODELE_LEGER a atteint son quota (chaque modèle a son propre quota)
MODELES_SECOURS = ["openai/gpt-oss-120b"]


# ---------- 1. Suggestion de catégorie par un petit LLM --------------------------

class Suggestion(BaseModel):
    categorie: Categorie


def suggerer_categories(issues: list[dict]) -> dict[int, str]:
    """Une catégorie suggérée par issue (mise en cache : relancer ne recoûte rien)."""
    from langchain_groq import ChatGroq

    cache = json.loads(CACHE_SUGGESTIONS.read_text(encoding="utf-8")) if CACHE_SUGGESTIONS.exists() else {}
    def classifieur_pour(modele: str):
        # reasoning_effort="low" : gpt-oss "réfléchit" moins -> beaucoup moins de tokens
        llm = ChatGroq(model=modele, temperature=0, max_retries=2, reasoning_effort="low")
        # json_schema + strict : Groq contraint la génération au schéma, donc la réponse
        # est toujours un JSON valide. En "tool calling" (défaut), gpt-oss-20b répondait
        # souvent en texte libre ("**question**") -> erreur 400 tool_use_failed.
        return llm.with_structured_output(Suggestion, method="json_schema", strict=True)

    # Quota Groq gratuit : 200 000 tokens/JOUR et 8 000 tokens/minute, PAR MODÈLE.
    # Si le modèle léger est épuisé (erreur 429), on bascule sur un autre modèle.
    classifieur = classifieur_pour(config.MODELE_LEGER).with_fallbacks(
        [classifieur_pour(m) for m in MODELES_SECOURS])
    consigne = ("Classify this FastAPI GitHub issue into one category: bug, feature_request, "
                "question, documentation, autre (spam, automated alert, translation, off-topic).")
    echecs = []
    for n, issue in enumerate(issues, start=1):
        cle = str(issue["numero"])
        if cle in cache:
            continue
        try:
            reponse = classifieur.invoke(
                f"{consigne}\n\nTitle: {issue['titre']}\nBody: {issue['corps'][:800]}")
        except Exception as erreur:  # une issue difficile ne doit pas tout bloquer
            # PAS de mise en cache : la prochaine exécution réessaiera cette issue
            print(f"  #{cle} : échec ({type(erreur).__name__}: {str(erreur)[:120]})")
            echecs.append(cle)
            continue
        finally:
            time.sleep(2.1)  # quota gratuit Groq : ~30 requêtes/minute
        cache[cle] = reponse.categorie
        print(f"  {n}/{len(issues)} #{cle} -> {cache[cle]}")
        CACHE_SUGGESTIONS.parent.mkdir(parents=True, exist_ok=True)
        CACHE_SUGGESTIONS.write_text(json.dumps(cache, indent=1), encoding="utf-8")
    if echecs:
        print(f"⚠ {len(echecs)} issue(s) non classée(s) (comptées comme 'bug' pour "
              f"l'échantillon) : relance 'preparer' pour les réessayer.")
    return {int(k): v for k, v in cache.items()}


# ---------- 2. Détection de ce qui est présent dans l'issue ---------------------

DETECTEURS = {
    "code_reproductible": r"```|^\s*(from|import) \w+|@app\.",
    "message_erreur": r"Traceback|Error:|Exception|\b(4\d\d|5\d\d)\b",
    "version_fastapi": r"fastapi\s*(version)?\s*[:=v]?\s*\d+\.\d+",
    "version_python": r"python\s*(version)?\s*[:=v]?\s*3\.\d+",
    "environnement": r"\b(windows|linux|macos|ubuntu|debian|docker|uvicorn|gunicorn|pydantic\s*[:=v]?\s*\d)",
    "etapes_reproduction": r"steps to reproduce|to reproduce|^\s*1\.\s",
    "comportement_attendu": r"expected|should (be|return)|instead of",
}
# Informations pertinentes selon la catégorie (même logique que le prompt de l'agent)
PERTINENTES = {
    "bug": ["version_fastapi", "version_python", "environnement", "code_reproductible",
            "message_erreur", "etapes_reproduction", "comportement_attendu"],
    "question": ["code_reproductible"],
    "feature_request": ["cas_usage"],
    "documentation": [],
    "autre": [],
}


def detecter(texte: str) -> dict[str, bool]:
    return {info: bool(re.search(motif, texte, re.IGNORECASE | re.MULTILINE))
            for info, motif in DETECTEURS.items()}


def pre_remplir_infos(categorie: str, issue: dict) -> list[str]:
    presentes = detecter(f"{issue['titre']}\n{issue['corps']}")
    manquantes = [i for i in PERTINENTES[categorie] if not presentes.get(i, False)]
    if categorie == "feature_request" and len(issue["corps"]) > 400:
        manquantes.remove("cas_usage")  # description longue : le besoin est sans doute expliqué
    # Le message d'erreur n'est exigible que si l'issue parle d'une erreur
    if "message_erreur" in manquantes and not re.search(r"error|fail|crash|exception", issue["corps"], re.I):
        manquantes.remove("message_erreur")
    return manquantes


# ---------- 3. Échantillon équilibré --------------------------------------------

def echantillonner(issues: list[dict], suggestions: dict[int, str]) -> list[dict]:
    hasard = random.Random(GRAINE)
    par_categorie: dict[str, list[dict]] = {c: [] for c in QUOTAS}
    for issue in issues:
        par_categorie[suggestions.get(issue["numero"], "bug")].append(issue)
    for liste in par_categorie.values():
        hasard.shuffle(liste)

    choisies, manque = [], 0
    for categorie, quota in QUOTAS.items():
        pris = par_categorie[categorie][:quota]
        manque += quota - len(pris)
        choisies += pris
    restants = [i for i in par_categorie["bug"] if i not in choisies]
    return choisies + restants[:manque]


# ---------- Commandes -------------------------------------------------------------

def preparer() -> None:
    # Ne jamais écraser un travail d'annotation déjà commencé
    if FICHIER_A_ANNOTER.exists() and "--forcer" not in sys.argv:
        deja = json.loads(FICHIER_A_ANNOTER.read_text(encoding="utf-8"))
        if any(c.get("valide") for c in deja):
            sys.exit(f"{FICHIER_A_ANNOTER.name} contient déjà des cas validés à la main : "
                     "je ne l'écrase pas. Ajoute --forcer pour repartir de zéro.")
    with (config.DOSSIER_RAW / "issues.jsonl").open(encoding="utf-8") as f:
        issues = [json.loads(l) for l in f]
    issues = [i for i in issues if len(i["corps"]) >= 50]  # corps vides : inannotables
    print(f"Suggestion de catégorie pour {len(issues)} issues (≈ 7 min la 1re fois)…")
    suggestions = suggerer_categories(issues)
    print("Répartition suggérée :", dict(Counter(suggestions.get(i["numero"], "?") for i in issues)))

    a_annoter = []
    for issue in echantillonner(issues, suggestions):
        suggestion = suggestions.get(issue["numero"], "bug")
        a_annoter.append({
            "numero": issue["numero"],
            "url": issue["url"],
            "titre": issue["titre"],
            "corps": issue["corps"],
            "suggestion_llm": suggestion,
            # --- À VÉRIFIER / CORRIGER À LA MAIN ---
            "categorie_attendue": suggestion,
            "informations_manquantes_attendues": pre_remplir_infos(suggestion, issue),
            "note": "",
            "valide": False,
        })
    FICHIER_A_ANNOTER.write_text(json.dumps(a_annoter, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] {len(a_annoter)} issues à annoter dans {FICHIER_A_ANNOTER}")


def completer() -> None:
    """Ajoute N bugs INCOMPLETS à a_annoter.json, sans toucher aux cas existants.

    But : le rappel des informations manquantes n'a de sens que s'il y a assez
    d'informations attendues. Les bugs complets ou les questions n'en apportent pas.
    Le tirage est aléatoire (graine fixe) parmi les bugs suggérés dont les règles
    détectent au moins MIN_MANQUANTES informations absentes.
    """
    nb = int(sys.argv[2]) if len(sys.argv) > 2 else 15
    min_manquantes = 3

    with (config.DOSSIER_RAW / "issues.jsonl").open(encoding="utf-8") as f:
        issues = [json.loads(l) for l in f]
    suggestions = {int(k): v for k, v in
                   json.loads(CACHE_SUGGESTIONS.read_text(encoding="utf-8")).items()}
    cas = json.loads(FICHIER_A_ANNOTER.read_text(encoding="utf-8"))
    deja = {c["numero"] for c in cas}

    candidates = [i for i in issues
                  if i["numero"] not in deja and len(i["corps"]) >= 50
                  and suggestions.get(i["numero"]) == "bug"
                  and len(pre_remplir_infos("bug", i)) >= min_manquantes]
    random.Random(GRAINE).shuffle(candidates)
    nouvelles = candidates[:nb]

    for issue in nouvelles:
        cas.append({
            "numero": issue["numero"], "url": issue["url"],
            "titre": issue["titre"], "corps": issue["corps"],
            "suggestion_llm": "bug",
            # --- À VÉRIFIER / CORRIGER À LA MAIN ---
            "categorie_attendue": "bug",
            "informations_manquantes_attendues": pre_remplir_infos("bug", issue),
            "note": "", "valide": False,
        })
    FICHIER_A_ANNOTER.write_text(json.dumps(cas, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] {len(nouvelles)} bugs incomplets ajoutés à la fin de {FICHIER_A_ANNOTER.name} "
          f"({len(candidates)} candidats) ; total {len(cas)} cas, "
          f"{sum(c['valide'] for c in cas)} déjà validés (inchangés).")
    for issue in nouvelles:
        print(f"  #{issue['numero']:<6} {issue['titre'][:70]}")
    print("⚠ Les catégories et informations pré-remplies ne sont que des suggestions : "
          "certaines issues seront en fait des questions. Corrige, mets \"valide\": true, "
          "puis lance finaliser et build_index.")


def finaliser() -> None:
    cas = json.loads(FICHIER_A_ANNOTER.read_text(encoding="utf-8"))
    valides, erreurs = [], []
    for c in cas:
        if not c["valide"]:
            continue
        if c["categorie_attendue"] not in CATEGORIES:
            erreurs.append(f"#{c['numero']} : catégorie inconnue '{c['categorie_attendue']}'")
        inconnues = set(c["informations_manquantes_attendues"]) - INFOS
        if inconnues:
            erreurs.append(f"#{c['numero']} : informations inconnues {sorted(inconnues)}")
        cas_valide = {k: c[k] for k in ("numero", "url", "titre", "corps", "categorie_attendue",
                                        "informations_manquantes_attendues", "note")}
        # Les NB_CAS_DEV premiers cas validés -> jeu "dev", les suivants -> jeu "test"
        cas_valide["split"] = "dev" if len(valides) < config.NB_CAS_DEV else "test"
        valides.append(cas_valide)
    if erreurs:
        sys.exit("Corrige ces erreurs puis relance :\n  " + "\n  ".join(erreurs))
    if not valides:
        sys.exit(f"Aucun cas validé dans {FICHIER_A_ANNOTER.name} (0/{len(cas)}) : "
                 f"{FICHIER_DATASET.name} n'a pas été modifié.\n"
                 "Pour chaque issue : vérifie categorie_attendue et "
                 "informations_manquantes_attendues (voir evals/GUIDE_ANNOTATION.md), "
                 'puis mets "valide": true. Relance ensuite finaliser.')

    FICHIER_DATASET.write_text(json.dumps(valides, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] {len(valides)}/{len(cas)} cas validés -> {FICHIER_DATASET}")
    print("Catégories :", dict(Counter(c["categorie_attendue"] for c in valides)))
    accord = sum(c["categorie_attendue"] == c["suggestion_llm"] for c in cas if c["valide"])
    print(f"Accord avec la suggestion du petit LLM : {accord}/{len(valides)}")
    print("⚠ Pense à reconstruire l'index : uv run python -m ingestion.build_index")


if __name__ == "__main__":
    commandes = {"preparer": preparer, "completer": completer, "finaliser": finaliser}
    if len(sys.argv) not in (2, 3) or sys.argv[1] not in commandes:
        sys.exit("Usage : python -m evals.annotate_helper "
                 "[preparer [--forcer] | completer [N] | finaliser]")
    commandes[sys.argv[1]]()