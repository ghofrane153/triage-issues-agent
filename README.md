# Assistant de triage d'issues (agents IA · MCP · RAG · tests de non-régression)

> Un agent IA reçoit une nouvelle issue GitHub et produit une fiche de qualification
> sourcée : catégorie, informations manquantes, issues similaires, passages de documentation.

## Objectif
_À compléter._

## Architecture
_Schéma à ajouter (étape 10)._

## Structure du dépôt
| Dossier | Rôle |
|---|---|
| `ingestion/` | Récupération des issues et de la doc, découpage, index FAISS |
| `mcp_server/` | Serveur MCP exposant 3 outils de recherche |
| `agent/` | Agent LangGraph produisant la fiche JSON (Pydantic) |
| `api/` | API FastAPI `POST /triage` |
| `demo/` | Page Streamlit |
| `evals/` | Jeu annoté + script d'évaluation |
| `tests/` | Tests unitaires |

## Installation
```powershell
uv sync
Copy-Item .env.example .env   # puis remplir les clés
```

## Démo
_À compléter._

## Résultats
_À compléter (scores d'évaluation)._

## Limites
_À compléter._
