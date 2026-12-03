"""Vérification des citations : le garde-fou "aucune affirmation sans source".

Le LLM propose des identifiants ; on ne garde que ceux qui ont VRAIMENT été
renvoyés par les outils MCP pendant cette exécution. Les autres sont supprimés
et notés dans citations_rejetees (mesuré par l'évaluation).
Les URL, fichiers et sections viennent des outils, jamais du LLM.
"""

from agent.schemas import (INFOS_PAR_CATEGORIE, FicheTriage, IssueSimilaire,
                           PassageDocumentation, SortieLLM)


def construire_fiche(sortie: SortieLLM, docs: list[dict], issues: list[dict]) -> FicheTriage:
    docs_par_id = {d["id"]: d for d in docs}
    issues_par_id = {i["id"]: i for i in issues}
    rejetees: list[str] = []

    passages, deja_vus = [], set()
    for choix in sortie.passages_documentation:
        source = docs_par_id.get(choix.id.strip())
        if source is None:
            rejetees.append(choix.id)
        elif source["id"] not in deja_vus:   # pas de doublon
            deja_vus.add(source["id"])
            passages.append(PassageDocumentation(
                id=source["id"], fichier=source["fichier"], section=source["section"],
                url=source["url"], raison=choix.raison))

    similaires = []
    for choix in sortie.issues_similaires:
        source = issues_par_id.get(choix.id.strip())
        if source is None:
            rejetees.append(choix.id)
        elif source["id"] not in deja_vus:
            deja_vus.add(source["id"])
            similaires.append(IssueSimilaire(
                id=source["id"], numero=source["numero"], titre=source["titre"],
                url=source["url"], raison=choix.raison))

    return FicheTriage(
        categorie=sortie.categorie,
        justification_categorie=sortie.justification_categorie,
        # Seules les informations pertinentes pour la catégorie choisie sont gardées
        informations_manquantes=sorted(
            set(sortie.informations_manquantes) & INFOS_PAR_CATEGORIE[sortie.categorie]),
        issues_similaires=similaires,
        passages_documentation=passages,
        resume=sortie.resume,
        citations_rejetees=rejetees,
    )