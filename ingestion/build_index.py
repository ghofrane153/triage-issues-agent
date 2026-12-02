"""Étape 2 : calcule les embeddings (all-MiniLM-L6-v2) et construit les index FAISS.

Deux index, chacun avec son fichier de métadonnées (même ordre que les vecteurs) :
  - data/index/docs.faiss   + docs.json    : passages de la documentation
  - data/index/issues.faiss + issues.json  : issues récupérées à l'étape 1

Les vecteurs sont normalisés et l'index est un produit scalaire (IndexFlatIP) :
le score renvoyé est donc la similarité cosinus (entre -1 et 1).

Prérequis :
    uv run python -m ingestion.fetch_issues
    uv run python -m ingestion.fetch_docs
Lancement :
    uv run python -m ingestion.build_index
"""

import json
import sys
from dataclasses import asdict

import faiss
import numpy as np
from sentence_transformers import SentenceTransformer

import config
from ingestion.chunking import decouper_markdown

DOSSIER_DEPOT = config.DOSSIER_RAW / "depot"
FICHIER_ISSUES = config.DOSSIER_RAW / "issues.jsonl"
TAILLE_MAX_ISSUE = 1000  # MiniLM ne lit que ~256 tokens : inutile d'en donner plus
TAILLE_EXTRAIT = 300     # aperçu du corps renvoyé par l'outil MCP


def url_doc(fichier: str, ancre: str) -> str:
    """docs/en/docs/tutorial/request-files.md -> <site>/tutorial/request-files/#ancre"""
    chemin = fichier.removeprefix(config.DOSSIER_DOCS_DEPOT + "/").removesuffix(".md")
    if chemin == "index":
        chemin = ""
    elif chemin.endswith("/index"):
        chemin = chemin.removesuffix("index")
    else:
        chemin += "/"
    url = f"{config.URL_SITE_DOCS}/{chemin}"
    return f"{url}#{ancre}" if ancre else url


def preparer_docs() -> tuple[list[str], list[dict]]:
    dossier_docs = DOSSIER_DEPOT / config.DOSSIER_DOCS_DEPOT
    fichiers = sorted(dossier_docs.rglob("*.md"))
    if not fichiers:
        raise FileNotFoundError(
            f"Aucune doc dans {dossier_docs}. Lance d'abord : uv run python -m ingestion.fetch_docs"
        )
    textes, metas = [], []
    for chemin in fichiers:
        relatif = chemin.relative_to(DOSSIER_DEPOT).as_posix()
        for p in decouper_markdown(relatif, chemin.read_text(encoding="utf-8")):
            # Le titre de section aide l'embedding à situer le passage
            textes.append(f"{p.section}\n\n{p.texte}")
            # id stable et court : c'est lui que l'agent citera comme source
            metas.append({"id": f"doc-{len(metas)}", **asdict(p),
                          "url": url_doc(p.fichier, p.ancre)})
    print(f"Docs : {len(fichiers)} fichiers -> {len(textes)} passages")
    return textes, metas


def preparer_issues() -> tuple[list[str], list[dict]]:
    if not FICHIER_ISSUES.exists():
        raise FileNotFoundError(
            f"{FICHIER_ISSUES} absent. Lance d'abord : uv run python -m ingestion.fetch_issues"
        )
    with FICHIER_ISSUES.open(encoding="utf-8") as f:
        issues = [json.loads(ligne) for ligne in f]
    textes = [f"{i['titre']}\n\n{i['corps'][:TAILLE_MAX_ISSUE]}" for i in issues]
    metas = [{"id": f"issue-{i['numero']}", **i,
              "extrait": " ".join(i["corps"].split())[:TAILLE_EXTRAIT]} for i in issues]
    print(f"Issues : {len(issues)}")
    return textes, metas


def construire(nom: str, textes: list[str], metas: list[dict], modele) -> None:
    vecteurs = modele.encode(
        textes, normalize_embeddings=True, batch_size=64, show_progress_bar=True
    )
    vecteurs = np.asarray(vecteurs, dtype="float32")
    index = faiss.IndexFlatIP(vecteurs.shape[1])
    index.add(vecteurs)
    faiss.write_index(index, str(config.DOSSIER_INDEX / f"{nom}.faiss"))
    (config.DOSSIER_INDEX / f"{nom}.json").write_text(
        json.dumps(metas, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(f"[OK] {nom}.faiss : {index.ntotal} vecteurs de dimension {index.d}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    config.DOSSIER_INDEX.mkdir(parents=True, exist_ok=True)
    docs = preparer_docs()
    issues = preparer_issues()
    modele = SentenceTransformer(config.MODELE_EMBEDDINGS, device="cpu")
    construire("docs", *docs, modele)
    construire("issues", *issues, modele)
    print(f"Index écrits dans {config.DOSSIER_INDEX}")


if __name__ == "__main__":
    main()
