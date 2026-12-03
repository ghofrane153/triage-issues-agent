"""Garde-fou n°3 : ne jamais demander une information DÉJÀ présente dans l'issue.

Détecteurs volontairement PRUDENTS (regex) : on ne retire une information que si
sa présence est quasi certaine. Mieux vaut laisser passer une demande inutile
que supprimer une vraie information manquante.
"""

import re

_FLAGS = re.IGNORECASE | re.MULTILINE

# Des lignes de code Python typiques (un bloc ``` seul ne suffit pas : ce peut être une traceback)
_CODE = r"^\s*(from \w[\w.]* import |import \w+|def \w+\(|async def \w+\(|@\w+\.(get|post|put|delete|patch)\(|class \w+\()"

DETECTEURS: dict[str, str] = {
    "version_fastapi": r"fastapi\s*(version)?\s*(==|:|v)?\s*\n*\s*v?\d+\.\d+",
    "version_python": r"python\s*(version)?\s*(==|:)?\s*\n*\s*3\.\d+",
    "code_reproductible": _CODE,
    # Un code de reproduction vaut des étapes (règle du guide d'annotation)
    "etapes_reproduction": _CODE + r"|steps to reproduce|to reproduce",
    # Une vraie trace ou une exception nommée, pas un simple code HTTP comme "422"
    "message_erreur": r"Traceback \(most recent call last\)|\b\w+(Error|Exception): ",
    "comportement_attendu": r"\bexpected\b|\bactual\b|\bshould (be|return|have|work)\b",
}


def infos_presentes(texte: str) -> set[str]:
    return {info for info, motif in DETECTEURS.items() if re.search(motif, texte, _FLAGS)}


def retirer_infos_presentes(infos: list[str], titre: str, corps: str) -> list[str]:
    """Retire les informations que le texte de l'issue contient déjà."""
    presentes = infos_presentes(f"{titre}\n{corps}")
    return sorted(i for i in infos if i not in presentes)