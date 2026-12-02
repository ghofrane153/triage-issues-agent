"""Logique de recherche, séparée du serveur MCP.

Avantage : on peut la tester et la réutiliser (API, évaluation)
sans passer par le protocole MCP.
"""

import json
from pathlib import Path

import faiss

import config

DOSSIER_DEPOT = config.DOSSIER_RAW / "depot"
TAILLE_MAX_FICHIER = 20_000  # caractères renvoyés au maximum par lire_fichier_depot


class MoteurRecherche:
    """Charge les deux index FAISS et le modèle d'embeddings une seule fois."""

    def __init__(self, modele=None):
        if modele is None:
            # Import ici : le chargement de sentence-transformers est lent
            from sentence_transformers import SentenceTransformer
            modele = SentenceTransformer(config.MODELE_EMBEDDINGS, device="cpu")
        self.modele = modele
        self.index, self.meta = {}, {}
        for nom in ("docs", "issues"):
            self.index[nom] = faiss.read_index(str(config.DOSSIER_INDEX / f"{nom}.faiss"))
            self.meta[nom] = json.loads(
                (config.DOSSIER_INDEX / f"{nom}.json").read_text(encoding="utf-8"))

    def _chercher(self, nom: str, texte: str, k: int) -> list[dict]:
        vecteur = self.modele.encode([texte], normalize_embeddings=True)
        scores, positions = self.index[nom].search(vecteur, k)
        return [{**self.meta[nom][p], "score": round(float(s), 3)}
                for s, p in zip(scores[0], positions[0]) if p != -1]

    def chercher_documentation(self, question: str, k: int = 4) -> list[dict]:
        return [{"id": r["id"], "fichier": r["fichier"], "section": r["section"],
                 "url": r["url"], "score": r["score"], "texte": r["texte"]}
                for r in self._chercher("docs", question, k)]

    def chercher_issues_similaires(self, texte: str, k: int = 5) -> list[dict]:
        return [{"id": r["id"], "numero": r["numero"], "titre": r["titre"],
                 "url": r["url"], "labels": r["labels"], "score": r["score"],
                 "extrait": r["extrait"]}
                for r in self._chercher("issues", texte, k)]


def lire_fichier_depot(chemin: str) -> dict:
    """Lit un fichier du dépôt téléchargé, en refusant toute sortie du dossier.

    Sécurité : sans ce contrôle, un chemin comme "../../.env" permettrait
    à l'IA de lire nos secrets (attaque "path traversal").
    """
    racine = DOSSIER_DEPOT.resolve()
    cible = (racine / chemin.strip().lstrip("/\\")).resolve()
    if not cible.is_relative_to(racine):
        raise ValueError("Chemin refusé : il sort du dépôt.")
    if not cible.is_file():
        raise FileNotFoundError(
            f"Fichier introuvable : {chemin}. Exemples valides : "
            "'fastapi/routing.py', 'docs/en/docs/tutorial/body.md'.")
    contenu = cible.read_text(encoding="utf-8")
    return {"chemin": cible.relative_to(racine).as_posix(),
            "tronque": len(contenu) > TAILLE_MAX_FICHIER,
            "contenu": contenu[:TAILLE_MAX_FICHIER]}