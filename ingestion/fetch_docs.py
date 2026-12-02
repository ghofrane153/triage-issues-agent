"""Étape 2 : récupère la documentation Markdown et le code source du dépôt.

Méthode (économe, sans cloner tout le dépôt) :
  1. une requête à l'API "git/trees" donne la liste de TOUS les fichiers ;
  2. on filtre : docs anglaises (.md) + code source Python du package ;
  3. on télécharge chaque fichier via raw.githubusercontent.com.

Les fichiers sont copiés dans data/raw/depot/ en gardant leur chemin d'origine,
ce qui permettra à l'outil MCP lire_fichier_depot(chemin) de les relire.
Le commit (SHA) téléchargé est noté dans manifest.json : on sait exactement
quelle version de la doc a été indexée (reproductibilité).

Lancement :
    uv run python -m ingestion.fetch_docs
"""

import json

import httpx

import config

DOSSIER_DEPOT = config.DOSSIER_RAW / "depot"
API = f"https://api.github.com/repos/{config.REPO_OWNER}/{config.REPO_NAME}"


def entetes() -> dict:
    return {
        "Authorization": f"Bearer {config.lire_secret('GITHUB_TOKEN')}",
        "Accept": "application/vnd.github+json",
    }


def fichier_utile(chemin: str) -> bool:
    """Garde la doc anglaise en Markdown et le code Python du package."""
    est_doc = chemin.startswith(config.DOSSIER_DOCS_DEPOT + "/") and chemin.endswith(".md")
    est_code = chemin.startswith(config.DOSSIER_CODE_DEPOT + "/") and chemin.endswith(".py")
    return est_doc or est_code


def main() -> None:
    with httpx.Client(headers=entetes(), timeout=30, follow_redirects=True) as client:
        # 1. Branche par défaut et SHA du dernier commit
        branche = client.get(API).raise_for_status().json()["default_branch"]
        sha = client.get(f"{API}/commits/{branche}").raise_for_status().json()["sha"]
        print(f"Branche {branche}, commit {sha[:7]}")

        # 2. Liste de tous les fichiers en une seule requête
        arbre = client.get(f"{API}/git/trees/{sha}", params={"recursive": "1"})
        chemins = [e["path"] for e in arbre.raise_for_status().json()["tree"]
                   if e["type"] == "blob" and fichier_utile(e["path"])]
        print(f"{len(chemins)} fichiers à télécharger")

        # 3. Téléchargement des fichiers bruts (ne consomme pas le quota API)
        base_raw = f"https://raw.githubusercontent.com/{config.REPO_OWNER}/{config.REPO_NAME}/{sha}"
        for numero, chemin in enumerate(chemins, start=1):
            contenu = client.get(f"{base_raw}/{chemin}").raise_for_status().text
            destination = DOSSIER_DEPOT / chemin
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(contenu, encoding="utf-8")
            if numero % 25 == 0 or numero == len(chemins):
                print(f"  {numero}/{len(chemins)}")

    # 4. Manifeste : quelle version a été récupérée
    manifeste = {"depot": f"{config.REPO_OWNER}/{config.REPO_NAME}", "commit": sha,
                 "nb_fichiers": len(chemins)}
    (DOSSIER_DEPOT / "manifest.json").write_text(json.dumps(manifeste, indent=2), encoding="utf-8")
    print(f"[OK] Fichiers copiés dans {DOSSIER_DEPOT}")


if __name__ == "__main__":
    main()