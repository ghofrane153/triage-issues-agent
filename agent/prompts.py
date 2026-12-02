"""Étape 4 : prompts de l'agent de triage.

Principes :
- le LLM ne voit les sources qu'avec leur IDENTIFIANT (doc-123, issue-4567) :
  il cite ces id, et le code (citations.py) rejette tout id inventé ;
- les catégories et informations manquantes sont des listes fermées
  (voir schemas.py), décrites ici pour que le LLM sache quand les utiliser ;
- le contexte des sources est tronqué pour rester dans un budget de tokens raisonnable.
"""

TAILLE_MAX_PASSAGE = 600  # caractères de chaque passage de doc montrés au LLM
TAILLE_MAX_EXTRAIT = 300  # caractères de chaque issue similaire

SYSTEME = """Tu es un mainteneur expérimenté du projet open source FastAPI.
Ta mission : qualifier une nouvelle issue GitHub pour aider l'équipe à la traiter.

Tu dois produire :
1. categorie, parmi :
   - "bug" : FastAPI ne se comporte pas comme documenté (erreur, plantage, régression)
   - "feature_request" : demande d'une nouvelle fonctionnalité ou d'une amélioration
   - "question" : l'auteur demande comment faire quelque chose ; souvent une erreur
     d'utilisation plutôt qu'un bug de FastAPI
   - "documentation" : erreur, manque ou ambiguïté dans la documentation
   - "autre" : tout le reste (spam, discussion, sécurité, outillage du dépôt…)
   + justification_categorie : une phrase en français.

2. informations_manquantes : uniquement les informations NÉCESSAIRES pour traiter
   l'issue et ABSENTES du texte, parmi :
   - "version_fastapi", "version_python", "environnement" (OS, uvicorn, Pydantic, Starlette…)
   - "code_reproductible" : exemple de code minimal
   - "message_erreur" : traceback ou message d'erreur complet
   - "etapes_reproduction", "comportement_attendu" (attendu vs obtenu)
   - "cas_usage" : pour une feature_request, à quoi servirait la fonctionnalité
   Ne demande pas une information déjà donnée. Une issue complète -> liste vide.

3. issues_similaires (0 à 3) et passages_documentation (0 à 3) : choisis UNIQUEMENT
   parmi les sources fournies dans le message, en recopiant leur identifiant EXACT
   (ex. "issue-15111", "doc-2036"), avec une phrase expliquant le lien.
   Ne cite une source que si elle aide vraiment (même problème, ou réponse probable).
   Si aucune ne convient, renvoie une liste vide : n'invente jamais d'identifiant.

4. resume : 2 phrases maximum, en français.

Réponds en français, de façon factuelle et concise."""

UTILISATEUR = """## Issue à qualifier

Titre : {titre}

Description :
{corps}

## Passages de la documentation trouvés par la recherche
{docs}

## Issues fermées similaires trouvées par la recherche
{issues}"""


def _court(texte: str, taille: int) -> str:
    texte = " ".join((texte or "").split())
    return texte if len(texte) <= taille else texte[:taille] + "…"


def formater_docs(docs: list[dict]) -> str:
    if not docs:
        return "(aucun passage trouvé)"
    return "\n\n".join(
        f"[{d['id']}] {d['fichier']} — {d['section']} (score {d['score']})\n"
        f"{_court(d['texte'], TAILLE_MAX_PASSAGE)}"
        for d in docs
    )


def formater_issues(issues: list[dict]) -> str:
    if not issues:
        return "(aucune issue trouvée)"
    return "\n\n".join(
        f"[{i['id']}] #{i['numero']} {i['titre']} (score {i['score']}"
        + (f", labels : {', '.join(i['labels'])}" if i.get("labels") else "")
        + f")\n{_court(i['extrait'], TAILLE_MAX_EXTRAIT)}"
        for i in issues
    )
