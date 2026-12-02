"""Étape 0 : vérifie que l'environnement est prêt.

Contrôles :
  1. version de Python
  2. présence des clés dans .env (affichées masquées)
  3. token GitHub valide (quota d'appels API restant)
  4. appel aux deux modèles Groq

Lancement (depuis la racine du dépôt) :
    uv run python -m scripts.verifier_installation
"""

import sys
import time

import httpx
from langchain_groq import ChatGroq

import config


def masquer(secret: str) -> str:
    """Affiche seulement le début et la fin d'un secret."""
    return f"{secret[:4]}…{secret[-4:]}" if len(secret) > 8 else "****"


def verifier_python() -> None:
    version = sys.version_info
    assert version >= (3, 11), f"Python 3.11+ requis, trouvé {version.major}.{version.minor}"
    print(f"[OK] Python {version.major}.{version.minor}.{version.micro}")


def verifier_cles() -> tuple[str, str]:
    groq = config.lire_secret("GROQ_API_KEY")
    github = config.lire_secret("GITHUB_TOKEN")
    print(f"[OK] GROQ_API_KEY = {masquer(groq)}")
    print(f"[OK] GITHUB_TOKEN = {masquer(github)}")
    return groq, github


def verifier_github(token: str) -> None:
    # /rate_limit ne consomme pas de quota : idéal pour tester un token
    reponse = httpx.get(
        "https://api.github.com/rate_limit",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
        timeout=15,
    )
    reponse.raise_for_status()
    quota = reponse.json()["resources"]["core"]
    print(f"[OK] Token GitHub valide : {quota['remaining']}/{quota['limit']} requêtes restantes")
    if quota["limit"] <= 60:
        print("     ⚠ Limite de 60 = token non pris en compte, vérifie GITHUB_TOKEN")


def verifier_groq(modele: str) -> None:
    llm = ChatGroq(
        model=modele,
        temperature=config.TEMPERATURE,
        # qwen3 "réfléchit" dans des balises <think> : on masque ce raisonnement
        reasoning_format="hidden" if "qwen3" in modele else None,
    )
    debut = time.perf_counter()
    reponse = llm.invoke("Réponds uniquement par le mot : pong")
    duree = time.perf_counter() - debut
    print(f"[OK] {modele} répond « {reponse.content.strip()} » en {duree:.1f} s")


def main() -> None:
    # Console Windows : forcer l'UTF-8 pour afficher correctement les accents
    sys.stdout.reconfigure(encoding="utf-8")
    print("=== Vérification de l'installation ===")
    verifier_python()
    _, token_github = verifier_cles()
    verifier_github(token_github)
    verifier_groq(config.MODELE_PRINCIPAL)
    verifier_groq(config.MODELE_LEGER)
    print(f"\nTout est prêt. Dépôt ciblé : {config.REPO_OWNER}/{config.REPO_NAME}")


if __name__ == "__main__":
    main()
    