"""API FastAPI de l'assistant de triage.

    GET  /health  -> vérifie que le service tourne
    POST /triage  -> {titre, corps} -> fiche de qualification (JSON)

La connexion au serveur MCP (et donc le chargement des index et du modèle
d'embeddings) est ouverte UNE seule fois au démarrage, dans le "lifespan",
puis partagée par toutes les requêtes.

Lancement :
    uv run uvicorn api.main:app --port 8000
Documentation interactive : http://localhost:8000/docs
"""

import logging
import time
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from agent.graph import agent_triage
from agent.schemas import FicheTriage

logger = logging.getLogger("api")


class DemandeTriage(BaseModel):
    titre: str = Field(min_length=3, max_length=300, examples=["File upload returns 422 error"])
    corps: str = Field(default="", max_length=20_000,
                       examples=["When I upload a file I always get a 422. What am I doing wrong?"])


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Au démarrage : ouvre l'agent (serveur MCP). À l'arrêt : le ferme proprement."""
    async with AsyncExitStack() as pile:
        if getattr(app.state, "trier", None) is None:  # les tests peuvent injecter un faux agent
            app.state.trier = await pile.enter_async_context(agent_triage())
        yield


app = FastAPI(
    title="Assistant de triage d'issues FastAPI",
    description="Agent IA (LangGraph + MCP + RAG) qui qualifie une nouvelle issue GitHub.",
    version="0.1.0",
    lifespan=lifespan,
)


@app.get("/health")
def sante() -> dict:
    return {"statut": "ok"}


@app.post("/triage", response_model=FicheTriage)
async def triage(demande: DemandeTriage, request: Request) -> FicheTriage:
    debut = time.perf_counter()
    try:
        fiche = await request.app.state.trier(demande.titre, demande.corps)
    except Exception as erreur:  # LLM indisponible, quota dépassé, sortie invalide…
        logger.exception("Échec du triage")
        raise HTTPException(status_code=502, detail=f"Échec de l'agent : {erreur}") from erreur
    logger.info("Triage en %.1f s -> %s", time.perf_counter() - debut, fiche.categorie)
    return fiche