"""Tests unitaires du découpage Markdown (rapides, sans réseau ni modèle).

Lancement :
    uv run pytest -q
"""

from ingestion.chunking import TAILLE_MAX, decouper_markdown

EXEMPLE = """# Request Body { #request-body }

When you need to send data from a client to your API, you send it as a request body.

## Import Pydantic { #import-pydantic }

First, you need to import BaseModel from pydantic, like in this example.

```python
# Ceci est un commentaire, PAS un titre
from pydantic import BaseModel
```

## Declare it as a parameter

Add it to your path operation, the same way you declared path parameters.
"""


def test_une_section_par_titre():
    passages = decouper_markdown("docs/en/docs/tutorial/body.md", EXEMPLE)
    assert [p.section for p in passages] == [
        "Request Body",
        "Request Body > Import Pydantic",
        "Request Body > Declare it as a parameter",
    ]


def test_ancre_et_fichier_conserves():
    passages = decouper_markdown("docs/en/docs/tutorial/body.md", EXEMPLE)
    assert passages[1].ancre == "import-pydantic"
    assert passages[2].ancre == ""
    assert all(p.fichier == "docs/en/docs/tutorial/body.md" for p in passages)


def test_commentaire_dans_code_pas_un_titre():
    passages = decouper_markdown("f.md", EXEMPLE)
    assert "Ceci est un commentaire" in passages[1].texte


def test_section_longue_recoupee():
    long = "# Titre\n\n" + "\n\n".join(["mot " * 60] * 10)  # ~2400 caractères
    passages = decouper_markdown("f.md", long)
    assert len(passages) > 1
    assert all(len(p.texte) <= TAILLE_MAX + 300 for p in passages)