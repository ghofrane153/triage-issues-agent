"""Tests de l'API avec un faux agent (pas de LLM ni de serveur MCP)."""

from fastapi.testclient import TestClient

from agent.schemas import FicheTriage
from api.main import app

FICHE = FicheTriage(categorie="question", justification_categorie="j",
                    informations_manquantes=["code_reproductible"],
                    issues_similaires=[], passages_documentation=[], resume="r")


async def faux_agent(titre: str, corps: str) -> FicheTriage:
    return FICHE


async def agent_en_panne(titre: str, corps: str) -> FicheTriage:
    raise RuntimeError("quota Groq dépassé")


def client(agent) -> TestClient:
    app.state.trier = agent
    return TestClient(app)


def test_triage_ok():
    with client(faux_agent) as c:
        reponse = c.post("/triage", json={"titre": "Upload 422", "corps": "help"})
    assert reponse.status_code == 200
    assert reponse.json()["categorie"] == "question"


def test_titre_trop_court_refuse():
    with client(faux_agent) as c:
        assert c.post("/triage", json={"titre": "x"}).status_code == 422


def test_agent_en_panne_renvoie_502():
    with client(agent_en_panne) as c:
        assert c.post("/triage", json={"titre": "Upload 422"}).status_code == 502