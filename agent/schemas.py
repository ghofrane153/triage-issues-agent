"""Modèles Pydantic de l'agent.

Deux niveaux :
- SortieLLM : ce que le LLM a le droit de produire. Il ne donne que des
  IDENTIFIANTS de sources (pas d'URL ni de nom de fichier) -> il ne peut pas
  inventer un lien.
- FicheTriage : la fiche finale, construite par le CODE à partir des
  identifiants validés et des métadonnées renvoyées par les outils MCP.

Les catégories et les informations manquantes sont des listes FERMÉES :
indispensable pour calculer précision et rappel à l'évaluation.
"""

from typing import Literal

from pydantic import BaseModel, Field

Categorie = Literal["bug", "feature_request", "question", "documentation", "autre"]

InfoManquante = Literal[
    "version_fastapi",       # version de FastAPI utilisée
    "version_python",        # version de Python
    "code_reproductible",    # exemple de code minimal qui reproduit le problème
    "message_erreur",        # traceback / message d'erreur complet
    "etapes_reproduction",   # étapes pour reproduire
    "comportement_attendu",  # comportement attendu vs obtenu
    "environnement",         # OS, serveur (uvicorn…), versions de Pydantic/Starlette
    "cas_usage",             # pour une demande de fonctionnalité : à quoi elle servirait
]

# Informations qu'on peut demander selon la catégorie (même règle que
# evals/GUIDE_ANNOTATION.md). Appliqué par le CODE après le LLM : par exemple,
# on ne demande jamais la version de Python pour une question ou une traduction.
INFOS_PAR_CATEGORIE: dict[str, set[str]] = {
    "bug": {"version_fastapi", "version_python", "environnement", "code_reproductible",
            "message_erreur", "etapes_reproduction", "comportement_attendu"},
    "question": {"code_reproductible"},
    "feature_request": {"cas_usage"},
    "documentation": set(),
    "autre": set(),
}


# ---------- Ce que produit le LLM ----------------------------------------------

class SourceChoisie(BaseModel):
    id: str = Field(description="Identifiant EXACT d'une source présente dans le contexte")
    raison: str = Field(description="Pourquoi cette source est utile (une phrase, en français)")


class SortieLLM(BaseModel):
    """Qualification d'une issue GitHub de FastAPI."""
    categorie: Categorie
    justification_categorie: str = Field(description="Une phrase, en français")
    informations_manquantes: list[InfoManquante] = Field(
        default_factory=list, description="Informations nécessaires mais absentes de l'issue")
    issues_similaires: list[SourceChoisie] = Field(
        default_factory=list, description="0 à 3 issues du contexte vraiment liées")
    passages_documentation: list[SourceChoisie] = Field(
        default_factory=list, description="0 à 3 passages du contexte vraiment utiles")
    resume: str = Field(description="Résumé de l'issue en 2 phrases maximum, en français")


# ---------- Fiche finale (construite par le code) -------------------------------

class IssueSimilaire(BaseModel):
    id: str
    numero: int
    titre: str
    url: str
    raison: str


class PassageDocumentation(BaseModel):
    id: str
    fichier: str
    section: str
    url: str
    raison: str


class FicheTriage(BaseModel):
    categorie: Categorie
    justification_categorie: str
    informations_manquantes: list[InfoManquante]
    issues_similaires: list[IssueSimilaire]
    passages_documentation: list[PassageDocumentation]
    resume: str
    citations_rejetees: list[str] = Field(
        default_factory=list, description="Identifiants inventés par le LLM, supprimés par le code")