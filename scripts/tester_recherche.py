"""Étape 2 : teste la recherche sémantique en ligne de commande.

Lancement :
    uv run python -m scripts.tester_recherche "how to upload a file"
"""

import json
import sys

import faiss
from sentence_transformers import SentenceTransformer

import config


def rechercher(nom_index: str, question: str, modele, k: int = 3) -> list[tuple[float, dict]]:
    index = faiss.read_index(str(config.DOSSIER_INDEX / f"{nom_index}.faiss"))
    meta = json.loads((config.DOSSIER_INDEX / f"{nom_index}.json").read_text(encoding="utf-8"))
    vecteur = modele.encode([question], normalize_embeddings=True)
    scores, positions = index.search(vecteur, k)
    return [(float(s), meta[p]) for s, p in zip(scores[0], positions[0])]


if __name__ == "__main__":
    question = " ".join(sys.argv[1:]) or "how to upload a file"
    modele = SentenceTransformer(config.MODELE_EMBEDDINGS, device="cpu")
    print(f"Question : {question}\n\n--- Documentation ---")
    for score, d in rechercher("docs", question, modele):
        print(f"[{score:.2f}] {d['fichier']} | {d['section']}\n       {d['url']}")
    print("\n--- Issues similaires ---")
    for score, d in rechercher("issues", question, modele):
        print(f"[{score:.2f}] #{d['numero']} {d['titre'][:70]}\n       {d['url']}")