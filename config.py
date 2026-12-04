"""Configuration centrale du projet.

Tout ce qui peut changer (dépôt cible, modèles, chemins, seuils) est ici,
pour ne jamais avoir de valeur "en dur" éparpillée dans le code.
Les secrets sont lus depuis le fichier .env (jamais committé).
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# --- Chemins -----------------------------------------------------------------
RACINE = Path(__file__).resolve().parent
load_dotenv(RACINE / ".env")  # charge les variables du .env dans l'environnement

DOSSIER_DATA = RACINE / "data"
DOSSIER_RAW = DOSSIER_DATA / "raw"
DOSSIER_INDEX = DOSSIER_DATA / "index"
DOSSIER_EVALS = RACINE / "evals"
DOSSIER_CODE_DEPOT = "fastapi"       # code source du package (pour lire_fichier_depot)
URL_SITE_DOCS = "https://fastapi.tiangolo.com"  # site public de la documentation

# --- Dépôt open source ciblé ---------------------------------------------------
# Pour passer au plan B, il suffit de changer ces 3 lignes
# (ex. "fastapi", "sqlmodel", "docs" ou "fastapi", "typer", "docs").
REPO_OWNER = "fastapi"
REPO_NAME = "fastapi"
DOSSIER_DOCS_DEPOT = "docs/en/docs"  # docs anglaises uniquement (pas les traductions)
NB_ISSUES = 200

# --- Modèles -----------------------------------------------------------------
MODELE_PRINCIPAL = "openai/gpt-oss-120b"     # rédaction de la fiche (meilleur en éval que qwen)
MODELE_LEGER = "openai/gpt-oss-20b"          # tâches simples (pré-annotation…)
MODELE_EMBEDDINGS = "sentence-transformers/all-MiniLM-L6-v2"  # tourne sur CPU
TEMPERATURE = 0.0  # réponses les plus stables possibles (important pour les évals)
# Effort de raisonnement envoyé à Groq ("none", "low", "medium", "high", "default" selon
# le modèle). None = on n'envoie rien et le modèle garde son réglage par défaut.
# Moins de raisonnement = moins de tokens de sortie, donc des évaluations moins chères.
REASONING_EFFORT: str | None = None

# --- Seuils de non-régression ---------------------------------------------------
# config.py — seuils fixés sur la v3 (dev 87/57/67, test 87/44/100), avec marge
SEUIL_PRECISION_CATEGORIE = 0.75
SEUIL_PRECISION_INFOS_MANQUANTES = 0.35
SEUIL_RAPPEL_INFOS_MANQUANTES = 0.55
SEUIL_CITATIONS_VALIDES = 1.00      # aucune tolérance : c'est la règle « aucune affirmation sans source »
MAX_ERREURS_AGENT = 2           # échecs techniques tolérés (quota, sortie invalide…)

# --- Jeux d'évaluation ------------------------------------------------------------
# Les NB_CAS_DEV premières issues de evals/dataset.json forment le jeu "dev" (on itère
# dessus) ; les suivantes forment le jeu "test" (vérification finale, rarement lancée).
NB_CAS_DEV = 30


def lire_secret(nom: str) -> str:
    """Renvoie un secret du .env, ou lève une erreur claire s'il manque."""
    valeur = os.getenv(nom, "").strip()
    if not valeur:
        raise RuntimeError(
            f"La variable {nom} est absente. Copie .env.example en .env et remplis-la."
        )
    return valeur