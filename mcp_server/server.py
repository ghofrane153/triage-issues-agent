"""Serveur MCP : expose 3 outils de recherche à n'importe quel client MCP
(notre agent LangGraph, Claude Desktop, MCP Inspector…).

Transport "stdio" : le client lance ce script et dialogue avec lui via
l'entrée/sortie standard. ⚠ Donc ne JAMAIS utiliser print() ici :
cela corromprait les messages du protocole (les logs vont sur stderr).

Lancement manuel (pour vérifier qu'il démarre ; Ctrl+C pour arrêter) :
    uv run python -m mcp_server.server
"""

import logging
import os
import sys
from pathlib import Path

# Permet aussi le lancement par chemin de fichier (python mcp_server/server.py)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("HF_HUB_OFFLINE", "1")  # modèle déjà téléchargé : pas d'appel réseau

# ⚠ Windows : importer torch / sentence-transformers AVANT mcp.run().
# Importées plus tard (au premier appel d'outil, pendant que le serveur lit
# stdin), ces bibliothèques natives tuent le processus sans aucun message
# -> côté client : "McpError: Connection closed".
import sentence_transformers  # noqa: E402, F401

from mcp.server.fastmcp import FastMCP  # noqa: E402

from mcp_server import retrieval  # noqa: E402

logging.basicConfig(level=logging.INFO, stream=sys.stderr)
mcp = FastMCP("triage-issues-fastapi")

# Chargé au premier appel d'outil (démarrage du serveur plus rapide)
_moteur: retrieval.MoteurRecherche | None = None


def moteur() -> retrieval.MoteurRecherche:
    global _moteur
    if _moteur is None:
        logging.info("Chargement des index et du modèle d'embeddings…")
        _moteur = retrieval.MoteurRecherche()
    return _moteur


# La docstring de chaque outil est envoyée au LLM : elle doit expliquer
# clairement QUAND et COMMENT utiliser l'outil.

@mcp.tool()
def chercher_documentation(question: str, nb_resultats: int = 4) -> dict:
    """Cherche dans la documentation officielle de FastAPI les passages les plus
    pertinents pour une question (en anglais de préférence).
    Renvoie pour chaque passage : id (à citer), fichier, section, url, score, texte."""
    return {"resultats": moteur().chercher_documentation(question, min(nb_resultats, 10))}


@mcp.tool()
def chercher_issues_similaires(texte: str, nb_resultats: int = 5) -> dict:
    """Cherche des issues GitHub déjà fermées de FastAPI qui ressemblent au texte
    donné (titre et/ou description d'une issue).
    Renvoie pour chaque issue : id (à citer), numero, titre, url, labels, score, extrait."""
    return {"resultats": moteur().chercher_issues_similaires(texte, min(nb_resultats, 10))}


@mcp.tool()
def lire_fichier_depot(chemin: str) -> dict:
    """Lit un fichier du dépôt FastAPI (code source ou documentation), par exemple
    'fastapi/routing.py' ou 'docs/en/docs/tutorial/body.md'.
    Utile pour vérifier un détail précis. Contenu tronqué à 20 000 caractères."""
    return retrieval.lire_fichier_depot(chemin)


if __name__ == "__main__":
    mcp.run()  # transport stdio par défaut