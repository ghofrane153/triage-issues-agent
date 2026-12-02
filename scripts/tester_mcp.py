"""Étape 3 : client MCP minimal qui teste le serveur de bout en bout.

Il fait exactement ce que fera l'agent (ou Claude Desktop) :
lancer le serveur, lister ses outils, puis les appeler.

Lancement :
    uv run python -m scripts.tester_mcp
"""

import asyncio
import json
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

import config

PARAMS_SERVEUR = StdioServerParameters(
    command=sys.executable,                 # le Python de l'environnement uv
    args=["-m", "mcp_server.server"],
    cwd=str(config.RACINE),
)


def afficher(resultat) -> None:
    """Affiche la réponse d'un outil (texte JSON) de façon lisible et courte."""
    if resultat.isError:
        print("   ERREUR :", resultat.content[0].text)
        return
    donnees = json.loads(resultat.content[0].text)
    for r in donnees.get("resultats", [donnees]):
        r = {k: (v[:80] + "…" if isinstance(v, str) and len(v) > 80 else v) for k, v in r.items()}
        print("  ", r)


async def main() -> None:
    async with stdio_client(PARAMS_SERVEUR) as (lecture, ecriture):
        async with ClientSession(lecture, ecriture) as session:
            await session.initialize()

            outils = await session.list_tools()
            print("Outils exposés :", [o.name for o in outils.tools], "\n")

            print("1) chercher_documentation('how to upload a file')")
            afficher(await session.call_tool(
                "chercher_documentation", {"question": "how to upload a file", "nb_resultats": 2}))

            print("\n2) chercher_issues_similaires('background tasks not executed')")
            afficher(await session.call_tool(
                "chercher_issues_similaires", {"texte": "background tasks not executed", "nb_resultats": 2}))

            print("\n3) lire_fichier_depot('fastapi/background.py')")
            afficher(await session.call_tool("lire_fichier_depot", {"chemin": "fastapi/background.py"}))

            print("\n4) Sécurité : lire_fichier_depot('../../.env') doit être REFUSÉ")
            afficher(await session.call_tool("lire_fichier_depot", {"chemin": "../../.env"}))


if __name__ == "__main__":
    asyncio.run(main())