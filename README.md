# 🧭 Assistant de triage d'issues GitHub (agent IA · MCP · RAG · évaluation continue)

Un agent IA qui reçoit une nouvelle issue du dépôt open source **FastAPI** et produit une
**fiche de qualification sourcée** :

- **catégorie** : bug, feature_request, question, documentation, autre
- **informations manquantes** à demander à l'auteur (version, code de reproduction, traceback…)
- **issues similaires** déjà traitées, avec liens
- **passages de documentation** utiles, avec citation de la source (fichier + section + lien)

**Aucune affirmation sans source** : chaque citation est vérifiée par le code, et une
évaluation automatique mesure la qualité de l'agent à chaque modification.

![Démo](docs/demo.png) <!-- capture d'écran de la page Streamlit, à ajouter -->

---

## Architecture

```mermaid
flowchart LR
    subgraph Ingestion
        GH[API GitHub<br/>200 issues fermées] --> IDX
        DOC[Docs Markdown<br/>découpées par section] --> IDX[(FAISS<br/>docs + issues<br/>all-MiniLM-L6-v2)]
    end
    subgraph Serveur MCP
        T1[chercher_documentation]
        T2[chercher_issues_similaires]
        T3[lire_fichier_depot]
    end
    IDX --> T1 & T2
    subgraph Agent LangGraph
        R[rechercher] --> W[rédiger<br/>LLM + Pydantic] --> V[vérifier<br/>3 garde-fous]
    end
    T1 & T2 --> R
    API[API FastAPI<br/>POST /triage] --> R
    UI[Démo Streamlit] --> API
    CD[Claude Desktop] -.-> T1 & T2 & T3
    EV[Évaluation<br/>GitHub Actions] --> API
```

**Les trois garde-fous déterministes** (le LLM juge, le code fait respecter les règles) :

| Garde-fou     | Rôle                                                                                                                                                                                     |
| ------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Citations     | Le LLM ne renvoie que des identifiants ; le code ne garde que ceux réellement renvoyés par les outils MCP et ajoute lui-même URL, fichier et section. Une source inventée est supprimée. |
| Règles métier | Seules les informations pertinentes pour la catégorie sont gardées (ex. jamais de « version de Python » pour une demande de documentation).                                              |
| Présence      | Une information déjà écrite dans l'issue (version, code, traceback…) n'est jamais demandée.                                                                                              |

## Stack

Python · uv · LangGraph · LangChain · SDK `mcp` officiel · FAISS · sentence-transformers
(CPU) · Pydantic · FastAPI · Streamlit · pytest · GitHub Actions · LLM via l'API Groq
(`openai/gpt-oss-120b`).

## Structure du dépôt

| Dossier       | Rôle                                                                     |
| ------------- | ------------------------------------------------------------------------ |
| `ingestion/`  | Récupération des issues et de la doc, découpage par section, index FAISS |
| `mcp_server/` | Serveur MCP (3 outils) ; logique de recherche testable séparément        |
| `agent/`      | Graphe LangGraph, prompts versionnés, schémas Pydantic, garde-fous       |
| `api/`        | API FastAPI `POST /triage`                                               |
| `demo/`       | Page Streamlit                                                           |
| `evals/`      | Jeu annoté (45 issues), guide d'annotation, script d'évaluation          |
| `tests/`      | Tests unitaires (sans LLM ni réseau)                                     |

## Installation

```powershell
uv sync
Copy-Item .env.example .env        # renseigner GROQ_API_KEY et GITHUB_TOKEN
uv run python -m scripts.verifier_installation
```

## Utilisation

```powershell
# 1. Ingestion (une fois)
uv run python -m ingestion.fetch_issues
uv run python -m ingestion.fetch_docs
uv run python -m ingestion.build_index

# 2. API + démo
uv run uvicorn api.main:app --port 8000          # documentation : http://localhost:8000/docs
uv run streamlit run demo/app.py

# 3. Tests et évaluation
uv run pytest -q
uv run python -m evals.run_eval                  # jeu dev (30 cas)
uv run python -m evals.run_eval --split test     # jeu test (15 cas, mesure finale)
```

**Serveur MCP dans Claude Desktop** (`claude_desktop_config.json`) :

```json
{
  "mcpServers": {
    "triage-fastapi": {
      "command": "uv",
      "args": [
        "--directory",
        "C:\\chemin\\vers\\triage-issues-agent",
        "run",
        "python",
        "-m",
        "mcp_server.server"
      ]
    }
  }
}
```

## Évaluation

**Jeu de référence** : 45 issues annotées à la main en suivant un
[guide d'annotation](evals/GUIDE_ANNOTATION.md) — 30 en **dev** (pour améliorer l'agent),
15 en **test** (jamais regardées pendant les améliorations, mesure finale).
L'échantillon est équilibré entre les catégories (les labels GitHub étaient rares et
dominés par « bug »). Ces issues sont **exclues de l'index** pour éviter toute fuite.

**Métriques** (calculées par du code, sans LLM-juge) :

- précision de la catégorie ;
- précision / rappel / F1 des informations manquantes (liste fermée de 8 valeurs) ;
- validité des citations (la source existe dans l'index, même fichier, même URL) ;
- fuites (l'issue évaluée ne doit jamais être citée comme similaire) ;
- coût en tokens par cas.

### Résultats (jeu dev, 30 issues)

| Version                              | Modèle              | Catégorie     | Infos : précision | Infos : rappel | Citations valides | Tokens / cas |
| ------------------------------------ | ------------------- | ------------- | ----------------- | -------------- | ----------------- | ------------ |
| v1 — prompt initial                  | qwen/qwen3.8-27b    | 73 %          | 20 %              | 92 %           | 100 %             | —            |
| v2 — règles du guide + filtre métier | qwen/qwen3.8-27b    | 83 %          | 28 %              | 58 %           | 100 %             | ~5 400       |
| v2                                   | openai/gpt-oss-120b | 83 %          | 31 %              | 67 %           | 100 %             | 3 249        |
| v3 — + garde-fou « présence »        | openai/gpt-oss-120b | _à compléter_ |                   |                |                   |              |

**Mesure finale sur le jeu test (15 issues jamais vues)** : _à compléter_.

Quelques constats :

- v1 → v2 : +10 points sur les catégories, mais le rappel des informations manquantes a
  chuté — une régression visible uniquement grâce à l'évaluation automatique.
- Sur une évaluation, le LLM a inventé 2 identifiants de sources ; le garde-fou les a
  supprimés (100 % de citations valides).
- `gpt-oss-120b` a été retenu : qualité équivalente, environ 40 % de tokens en moins.

### Intégration continue

- `tests.yml` : tests unitaires à chaque push (gratuit, sans LLM).
- `eval.yml` : évaluation de l'agent, qui **échoue si un score passe sous son seuil**.
  Lancée manuellement ou quand le code de l'agent change, car elle consomme le quota de
  l'API LLM.

## Limites

- **Petit jeu d'évaluation** (45 issues, ~16 informations manquantes attendues en dev) :
  une seule erreur fait varier certains scores de plusieurs points.
- **Un seul annotateur** : certaines catégories sont ambiguës (bug / question,
  bug / feature) et les règles d'annotation sont un choix discutable.
- **Prompt amélioré en regardant le jeu dev** : risque de surapprentissage, d'où le jeu
  test séparé.
- **LLM non déterministe** même à température 0 : les seuils de la CI gardent une marge.
- **Liste fermée d'informations manquantes** : une information utile hors liste
  (ex. « quelle fonction ? ») ne peut pas être demandée.
- **Pertinence des citations non mesurée** : on vérifie qu'une source existe, pas
  qu'elle est utile (piste : LLM-juge validé sur un échantillon annoté).
- **Quota gratuit de l'API** : environ 2 évaluations complètes par jour.
- **Base d'issues réduite** (200 issues, dont 45 réservées à l'évaluation) : en
  production, toutes les issues fermées seraient indexées.

## Pistes d'amélioration

- Agent v2 qui choisit lui-même ses outils (dont `lire_fichier_depot`), comparé à la v1
  avec la même évaluation.
- LLM-juge pour la pertinence des citations.
- Traçage LangSmith (prompts, tokens et durée par nœud).
- Mise à jour incrémentale de l'index.
