"""Étape 1 : récupère ~200 issues fermées via l'API GitHub -> data/raw/issues.jsonl.

Une ligne JSON par issue. Les pull requests (renvoyées aussi par l'endpoint
/issues) sont écartées.

Lancement (depuis la racine du dépôt) :
    uv run python -m ingestion.fetch_issues
"""

import json
import sys

import httpx

import config

FICHIER = config.DOSSIER_RAW / "issues.jsonl"
URL = f"https://api.github.com/repos/{config.REPO_OWNER}/{config.REPO_NAME}/issues"
PAR_PAGE = 100  # maximum autorisé par l'API


def normaliser(brute: dict) -> dict:
    """Garde uniquement les champs utiles au projet, avec des noms en français."""
    return {
        "numero": brute["number"],
        "titre": brute["title"],
        "corps": brute.get("body") or "",
        "labels": [label["name"] for label in brute.get("labels", [])],
        "raison_fermeture": brute.get("state_reason"),  # completed / not_planned / duplicate
        "cree_le": brute["created_at"],
        "ferme_le": brute.get("closed_at"),
        "auteur": (brute.get("user") or {}).get("login"),
        "nb_commentaires": brute.get("comments", 0),
        "url": brute["html_url"],
    }


def recuperer(client: httpx.Client) -> list[dict]:
    issues: list[dict] = []
    page = 1
    while len(issues) < config.NB_ISSUES:
        reponse = client.get(
            URL,
            params={
                "state": "closed",
                "sort": "created",
                "direction": "desc",
                "per_page": PAR_PAGE,
                "page": page,
            },
        )
        reponse.raise_for_status()
        lot = reponse.json()
        if not lot:  # plus de pages
            break
        issues += [normaliser(i) for i in lot if "pull_request" not in i]
        print(f"  page {page} : {len(issues)} issues cumulées")
        page += 1
    return issues[: config.NB_ISSUES]


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    print(f"=== Récupération des issues de {config.REPO_OWNER}/{config.REPO_NAME} ===")
    token = config.lire_secret("GITHUB_TOKEN")
    en_tetes = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    with httpx.Client(headers=en_tetes, timeout=30) as client:
        issues = recuperer(client)

    FICHIER.parent.mkdir(parents=True, exist_ok=True)
    with FICHIER.open("w", encoding="utf-8") as f:
        for issue in issues:
            f.write(json.dumps(issue, ensure_ascii=False) + "\n")
    print(f"[OK] {len(issues)} issues écrites dans {FICHIER}")


if __name__ == "__main__":
    main()
