"""Étape 2 : découpage des fichiers Markdown en passages ("chunks").

Principe : on coupe sur les titres (#, ##, ###) pour que chaque passage
corresponde à une section identifiable -> on peut citer "fichier + section".
Si une section est trop longue, on la recoupe par paragraphes, car le modèle
d'embeddings (MiniLM) ne lit qu'environ 256 tokens (~1000 caractères).
"""

import re
from dataclasses import dataclass

TAILLE_MAX = 1000  # caractères par passage

# Titre Markdown, avec ancre optionnelle façon FastAPI : "## Titre { #ancre }"
MOTIF_TITRE = re.compile(r"^(#{1,3})\s+(.*?)\s*(?:\{\s*#([\w-]+)\s*\})?\s*$")


@dataclass
class Passage:
    fichier: str   # chemin relatif dans le dépôt, ex. docs/en/docs/tutorial/body.md
    section: str   # fil d'Ariane des titres, ex. "Request Body > Import Pydantic"
    ancre: str     # ancre HTML de la section (pour construire un lien), ou ""
    texte: str


def _decouper_long(texte: str) -> list[str]:
    """Regroupe les paragraphes en morceaux de TAILLE_MAX caractères maximum."""
    morceaux, courant = [], ""
    for paragraphe in texte.split("\n\n"):
        if courant and len(courant) + len(paragraphe) > TAILLE_MAX:
            morceaux.append(courant.strip())
            courant = ""
        courant += paragraphe + "\n\n"
    if courant.strip():
        morceaux.append(courant.strip())
    return morceaux


def decouper_markdown(fichier: str, contenu: str) -> list[Passage]:
    """Transforme un fichier Markdown en liste de passages avec métadonnées."""
    passages: list[Passage] = []
    titres: dict[int, str] = {}   # niveau -> titre courant (pour le fil d'Ariane)
    ancre = ""
    lignes_section: list[str] = []
    dans_code = False             # un "# commentaire" dans un bloc de code n'est pas un titre

    def fermer_section() -> None:
        texte = "\n".join(lignes_section).strip()
        if len(texte) < 30:       # on ignore les sections quasi vides
            return
        section = " > ".join(titres[n] for n in sorted(titres)) or "(début du fichier)"
        for morceau in _decouper_long(texte):
            passages.append(Passage(fichier, section, ancre, morceau))

    for ligne in contenu.splitlines():
        if ligne.strip().startswith("```"):
            dans_code = not dans_code
        correspondance = None if dans_code else MOTIF_TITRE.match(ligne)
        if correspondance:
            fermer_section()
            niveau = len(correspondance.group(1))
            titres = {n: t for n, t in titres.items() if n < niveau}  # oublie les sous-titres
            titres[niveau] = correspondance.group(2)
            ancre = correspondance.group(3) or ""
            lignes_section = []
        else:
            lignes_section.append(ligne)
    fermer_section()
    return passages