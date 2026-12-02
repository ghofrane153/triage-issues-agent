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
MODELE_PRINCIPAL = "qwen/qwen3.8-27b"        # rédaction de la fiche
MODELE_LEGER = "openai/gpt-oss-20b"          # tâches simples (pré-annotation…)
MODELE_EMBEDDINGS = "sentence-transformers/all-MiniLM-L6-v2"  # tourne sur CPU
TEMPERATURE = 0.0  # réponses les plus stables possibles (important pour les évals)

# --- Seuils de non-régression (ajustés à l'étape 7) ----------------------------
SEUIL_PRECISION_CATEGORIE = 0.70
SEUIL_RAPPEL_INFOS_MANQUANTES = 0.60
SEUIL_CITATIONS_VALIDES = 1.00  # aucune citation inventée tolérée


def lire_secret(nom: str) -> str:
    """Renvoie un secret du .env, ou lève une erreur claire s'il manque."""
    valeur = os.getenv(nom, "").strip()
    if not valeur:
        raise RuntimeError(
            f"La variable {nom} est absente. Copie .env.example en .env et remplis-la."
        )
    return valeur