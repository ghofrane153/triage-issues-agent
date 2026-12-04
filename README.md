# 🧭 Assistant de triage d'issues GitHub (agent IA · MCP · RAG · évaluation continue)

![Tests unitaires](https://github.com/<ton-compte>/triage-issues-agent/actions/workflows/tests.yml/badge.svg)
![Évaluation de l'agent](https://github.com/<ton-compte>/triage-issues-agent/actions/workflows/eval.yml/badge.svg)

Un agent IA qui reçoit une nouvelle issue du dépôt open source **FastAPI** et produit une
**fiche de qualification sourcée** :

- **catégorie** : bug, feature_request, question, documentation, autre
- **informations manquantes** à demander à l'auteur (version, code de reproduction, traceback…)
- **issues similaires** déjà traitées, avec liens
- **passages de documentation** utiles, avec citation de la source (fichier + section + lien)

**Aucune affirmation sans source** : chaque citation est vérifiée par le code, et une
évaluation automatique mesure la qualité de l'agent à chaque modification.

**Résultats sur 15 issues jamais vues** : 87 % de catégories correctes, 100 % de citations
valides, 0 fuite.

![Démo](docs/demo.png)

---

## Architecture

```mermaid
flowchart LR
    subgraph Ingestion
        GH[API GitHub<br/>issues fermées] --> IDX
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
    EV[Évaluation<br/>GitHub Actions] --> R
```

**Le parcours d'une issue :**

1. **Rechercher** : l'agent appelle en parallèle deux outils du serveur MCP, qui
   interrogent l'index FAISS (5 passages de documentation, 5 issues similaires).
2. **Rédiger** : le LLM reçoit l'issue et ce contexte, et répond dans un schéma Pydantic
   imposé. Pour les sources, il ne donne que des **identifiants**, jamais d'URL.
3. **Vérifier** : trois garde-fous déterministes nettoient la réponse (le LLM juge, le
   code fait respecter les règles).

| Garde-fou     | Rôle                                                                                                                                                                   |
| ------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Citations     | Le code ne garde que les identifiants réellement renvoyés par les outils MCP et ajoute lui-même URL, fichier et section. Une source inventée est supprimée et comptée. |
| Règles métier | Seules les informations pertinentes pour la catégorie sont gardées (ex. jamais de « version de Python » pour une demande de documentation).                            |
| Présence      | Une information déjà écrite dans l'issue (version, code, traceback…) n'est jamais demandée.                                                                            |

**Le serveur MCP** expose trois outils avec le SDK officiel `mcp` (transport stdio) :
`chercher_documentation`, `chercher_issues_similaires` et `lire_fichier_depot`. Le même
serveur fonctionne avec l'agent et avec Claude Desktop. L'outil de lecture refuse tout
chemin qui sort du dépôt (protection contre l'injection de prompt).

## Stack

Python · uv · LangGraph · LangChain · SDK `mcp` officiel · FAISS · sentence-transformers
(CPU) · Pydantic · FastAPI · Streamlit · pytest · GitHub Actions · LLM via l'API Groq
(`openai/gpt-oss-120b`).

## Structure du dépôt

| Dossier       | Rôle                                                                       |
| ------------- | -------------------------------------------------------------------------- |
| `ingestion/`  | Récupération des issues et de la doc, découpage par section, index FAISS   |
| `data/index/` | Index FAISS et métadonnées (versionnés pour la CI)                         |
| `mcp_server/` | Serveur MCP (3 outils) ; logique de recherche testable séparément          |
| `agent/`      | Graphe LangGraph, prompts versionnés, schémas Pydantic, garde-fous         |
| `api/`        | API FastAPI `POST /triage`                                                 |
| `demo/`       | Page Streamlit                                                             |
| `evals/`      | Jeu annoté (45 issues), guide d'annotation, script d'évaluation, résultats |
| `scripts/`    | Vérification de l'installation, analyse des rapports, résumé pour la CI    |
| `tests/`      | Tests unitaires (sans LLM ni réseau)                                       |

## Installation

Prérequis : Python 3.12, [uv](https://docs.astral.sh/uv/), une clé API Groq et un token
GitHub en lecture seule (dépôts publics).

```powershell
uv sync
Copy-Item .env.example .env        # renseigner GROQ_API_KEY et GITHUB_TOKEN
uv run python -m scripts.verifier_installation
```

Aucun secret n'est versionné : `.env` est exclu par le `.gitignore`, et la CI reçoit la
clé par les secrets GitHub.

## Utilisation

```powershell
# 1. Ingestion (une fois ; l'index est déjà fourni dans data/index/)
uv run python -m ingestion.fetch_issues
uv run python -m ingestion.fetch_docs
uv run python -m ingestion.build_index

# 2. API + démo (deux terminaux)
uv run uvicorn api.main:app --port 8000          # documentation : http://localhost:8000/docs
uv run streamlit run demo/app.py                 # http://localhost:8501

# 3. Tests et évaluation
uv run pytest -q
uv run python -m evals.run_eval                  # jeu dev (30 cas)
uv run python -m evals.run_eval --split test     # jeu test (15 cas, mesure finale)
uv run python -m scripts.analyser_rapport        # détail des erreurs du dernier rapport
```

Exemple d'appel de l'API :

```powershell
$demande = @{ titre = "File upload returns 422 error"; corps = "I always get a 422. What am I doing wrong?" } | ConvertTo-Json
Invoke-RestMethod -Uri http://localhost:8000/triage -Method Post -ContentType "application/json" -Body $demande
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
[guide d'annotation](evals/GUIDE_ANNOTATION.md) :

- **30 en dev**, pour analyser les erreurs et améliorer l'agent ;
- **15 en test**, jamais regardées pendant les améliorations, mesurées une seule fois.

L'échantillon est équilibré entre les catégories : les labels GitHub étaient rares et
dominés par « bug », et un petit LLM n'était d'accord avec l'annotation humaine que sur
60 % des catégories. Les 45 issues sont **exclues de l'index** pour éviter toute fuite.

**Métriques** (calculées par du code, sans LLM-juge) :

- précision de la catégorie ;
- précision / rappel / F1 des informations manquantes (liste fermée de 8 valeurs) ;
- validité des citations (la source existe dans l'index, avec le même fichier et la même URL) ;
- fuites (l'issue évaluée ne doit jamais être citée comme similaire) ;
- coût en tokens par cas.

### Résultats sur le jeu dev (30 issues)

| Version                              | Modèle                  | Catégorie | Infos : précision | Infos : rappel | Citations valides | Tokens / cas |
| ------------------------------------ | ----------------------- | --------- | ----------------- | -------------- | ----------------- | ------------ |
| v1 — prompt initial                  | qwen/qwen3.8-27b        | 73 %      | 20 %              | 92 %           | 100 %             | —            |
| v2 — règles du guide + filtre métier | qwen/qwen3.8-27b        | 83 %      | 28 %              | 58 %           | 100 %             | ~5 400       |
| v2                                   | openai/gpt-oss-120b     | 83 %      | 31 %              | 67 %           | 100 %             | 3 249        |
| **v3 — + garde-fou « présence »**    | **openai/gpt-oss-120b** | **87 %**  | **57 %**          | **67 %**       | **100 %**         | **3 454**    |

### Mesure finale sur le jeu test (15 issues jamais vues, v3)

| Catégorie | Infos : précision | Infos : rappel | Infos : F1 | Citations valides    | Fuites |
| --------- | ----------------- | -------------- | ---------- | -------------------- | ------ |
| 87 %      | 44 %              | 100 %          | 62 %       | 100 % (37 citations) | 0      |

Les catégories et le F1 sont identiques en dev et en test : le prompt n'a pas surappris le
jeu dev. L'annotation de l'issue #15111 était discutée avant la mesure ; requalifiée en
bug, la précision des catégories serait de 93 %. Le score officiel reste 87 %.

### Ce que l'évaluation a permis de voir

- **v1 → v2** : +10 points sur les catégories, mais le rappel des informations manquantes
  a chuté — une régression visible uniquement grâce à l'évaluation automatique.
- **v2 → v3** : le garde-fou « présence » a presque doublé la précision des informations
  manquantes sans toucher au rappel. Son effet avait d'abord été vérifié hors ligne sur
  les annotations (1 seule information retirée à tort sur 16), sans appel au LLM.
- **Garde-fou des citations** : au cours des évaluations, le LLM a inventé des
  identifiants de sources ; ils ont été supprimés automatiquement (100 % de citations
  valides).
- **Erreurs restantes en dev** : 3 des 4 portent sur des issues jugées ambiguës dès
  l'annotation (bug / question, bug / feature).
- **Choix du modèle** : `gpt-oss-120b` a été retenu pour une qualité équivalente avec
  environ 40 % de tokens en moins, sous la contrainte du quota gratuit.
- **Non-déterminisme** : une même issue a changé de catégorie entre deux exécutions
  identiques, d'où une marge dans les seuils.

### Intégration continue

| Workflow    | Déclenchement                    | Contenu                                                                        |
| ----------- | -------------------------------- | ------------------------------------------------------------------------------ |
| `tests.yml` | À chaque push et pull request    | Tests unitaires, gratuits, sans LLM                                            |
| `eval.yml`  | Manuel (bouton « Run workflow ») | Évaluation de l'agent sur le jeu dev ; échoue si un score passe sous son seuil |

Seuils de non-régression, fixés sous les scores dev et test de la v3 avec une marge pour
la variabilité du LLM (ils auraient bloqué les versions v1 et v2) :

| Métrique                      | Seuil        |
| ----------------------------- | ------------ |
| Précision catégorie           | 75 %         |
| Infos manquantes : précision  | 35 %         |
| Infos manquantes : rappel     | 55 %         |
| Citations valides             | 100 %        |
| Erreurs techniques de l'agent | 2 au maximum |

L'évaluation est manuelle parce qu'une exécution consomme environ 100 000 tokens, soit la
moitié du quota journalier gratuit. Le script reprend automatiquement une évaluation
interrompue grâce à un cache par cas.

## Limites

- **Petit jeu d'évaluation** (45 issues) : un seul cas fait varier certains scores de
  3 à 7 points.
- **Un seul annotateur** : certaines catégories sont ambiguës, et les règles d'annotation
  sont un choix discutable (ex. une proposition de traduction est classée « autre »).
- **Pertinence des citations non mesurée** : on vérifie qu'une source existe, pas
  qu'elle est utile.
- **Recherche sémantique seule** : les termes exacts (codes d'erreur, noms de fonctions,
  versions) sont mal pris en compte.
- **Liste fermée d'informations manquantes** : une information utile hors liste
  (ex. « quelle fonction ? ») ne peut pas être demandée.
- **Graphe fixe** : l'agent appelle toujours les mêmes outils ; `lire_fichier_depot`
  sert à Claude Desktop mais pas encore à l'agent.
- **LLM non déterministe**, même à température 0.
- **Quota gratuit de l'API** : environ 2 évaluations complètes par jour.
- **Base d'issues réduite**, dont 45 issues réservées à l'évaluation : en production,
  toutes les issues fermées seraient indexées.

## Pistes d'amélioration

- Recherche hybride : sémantique + mots-clés (BM25).
- LLM-juge pour la pertinence des citations, validé sur un échantillon annoté à la main.
- Agent qui choisit lui-même ses outils (dont `lire_fichier_depot`), comparé à la v3
  avec la même évaluation.
- Deuxième annotateur sur les cas ambigus, pour mesurer l'accord inter-annotateurs.
- Traçage LangSmith (prompts, tokens et durée par nœud).
- Mise à jour incrémentale de l'index.
