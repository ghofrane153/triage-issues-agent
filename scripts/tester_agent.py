"""Étape 4 : lance l'agent sur une issue et affiche la fiche JSON.

Lancement :
    uv run python -m scripts.tester_agent              # issue d'exemple
    uv run python -m scripts.tester_agent 15111        # une issue de data/raw/issues.jsonl
"""

import asyncio
import json
import sys
import time

import config
from agent.graph import agent_triage

EXEMPLE = {
    "titre": "File upload returns 422 error",
    "corps": "When I try to upload a file to my endpoint I always get a 422 Unprocessable "
             "Entity. I followed the tutorial. What am I doing wrong?",
}


def charger_issue(numero: int) -> dict:
    with (config.DOSSIER_RAW / "issues.jsonl").open(encoding="utf-8") as f:
        for ligne in f:
            issue = json.loads(ligne)
            if issue["numero"] == numero:
                return {"titre": issue["titre"], "corps": issue["corps"]}
    raise SystemExit(f"Issue #{numero} absente de issues.jsonl")


async def main() -> None:
    issue = charger_issue(int(sys.argv[1])) if len(sys.argv) > 1 else EXEMPLE
    print(f"Issue : {issue['titre']}\n")
    async with agent_triage() as trier:
        debut = time.perf_counter()
        fiche = await trier(issue["titre"], issue["corps"])
        print(fiche.model_dump_json(indent=2))
        print(f"\nDurée : {time.perf_counter() - debut:.1f} s")


if __name__ == "__main__":
    asyncio.run(main())