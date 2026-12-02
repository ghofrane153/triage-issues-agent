"""Étape 1 : statistiques sur les issues récupérées.

Sert à décider si le dépôt ciblé convient au projet :
assez d'issues, catégories variées, corps de texte exploitables.

Lancement :
    uv run python -m scripts.stats_issues
"""

import json
import sys
from collections import Counter

import config

FICHIER = config.DOSSIER_RAW / "issues.jsonl"


def charger() -> list[dict]:
    with FICHIER.open(encoding="utf-8") as f:
        return [json.loads(ligne) for ligne in f]


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # accents/emojis dans les titres
    issues = charger()
    n = len(issues)
    print(f"=== {n} issues dans {FICHIER.name} ===\n")

    # 1. Labels : donnent une idée des catégories disponibles
    labels = Counter(label for i in issues for label in i["labels"])
    sans_label = sum(1 for i in issues if not i["labels"])
    print("Labels les plus fréquents :")
    for label, compte in labels.most_common(15):
        print(f"  {compte:4d}  {label}")
    print(f"  {sans_label:4d}  (aucun label)\n")

    # 2. Raison de fermeture
    raisons = Counter(i["raison_fermeture"] for i in issues)
    print("Raison de fermeture :", dict(raisons), "\n")

    # 3. Qualité du texte : corps vides ou très courts = peu utiles
    longueurs = sorted(len(i["corps"]) for i in issues)
    vides = sum(1 for l in longueurs if l < 50)
    print(f"Corps < 50 caractères : {vides}/{n}")
    print(f"Longueur médiane du corps : {longueurs[n // 2]} caractères\n")

    # 4. Période couverte
    dates = sorted(i["cree_le"][:10] for i in issues)
    print(f"Période : du {dates[0]} au {dates[-1]}\n")

    # 5. Aperçu de quelques titres pour juger "à l'œil"
    print("Exemples de titres :")
    for issue in issues[:: max(1, n // 12)][:12]:
        print(f"  #{issue['numero']:<6} {issue['titre'][:80]}")


if __name__ == "__main__":
    main()