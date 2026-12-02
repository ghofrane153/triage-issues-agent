"""Agent de triage (version 1) : un graphe LangGraph à étapes fixes.

    START -> rechercher -> rediger -> verifier -> END

- rechercher : appelle les outils MCP (doc + issues similaires) en parallèle
- rediger    : le LLM (Groq, qwen3-32b) produit une SortieLLM validée par Pydantic
- verifier   : le code ne garde que les citations réellement renvoyées par les outils

Pourquoi un graphe fixe d'abord ? Il est prévisible, rapide et facile à évaluer.
La version 2 (étape 9) laissera le LLM choisir lui-même ses outils, et on
comparera les deux avec les mêmes tests.
"""

import asyncio
import json
import sys
from contextlib import asynccontextmanager
from typing import TypedDict

from langchain_groq import ChatGroq
from langgraph.graph import END, START, StateGraph
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

import config
from agent import prompts
from agent.citations import construire_fiche
from agent.schemas import FicheTriage, SortieLLM

TAILLE_MAX_ISSUE = 3000  # caractères de l'issue envoyés au LLM


class Etat(TypedDict, total=False):
    """Ce qui circule entre les nœuds du graphe."""
    titre: str
    corps: str
    docs: list[dict]
    issues: list[dict]
    sortie_llm: SortieLLM
    fiche: FicheTriage


async def appeler_outil(session: ClientSession, nom: str, arguments: dict) -> list[dict]:
    """Appelle un outil MCP et renvoie la liste 'resultats' (JSON)."""
    resultat = await session.call_tool(nom, arguments)
    if resultat.isError:
        raise RuntimeError(f"Outil {nom} en erreur : {resultat.content[0].text}")
    return json.loads(resultat.content[0].text)["resultats"]


def construire_graphe(session: ClientSession, llm=None):
    """Construit le graphe. La session MCP est ouverte une seule fois par l'appelant."""
    if llm is None:
        llm = ChatGroq(model=config.MODELE_PRINCIPAL, temperature=config.TEMPERATURE,
                       reasoning_format="hidden", max_retries=3)
    # Le LLM doit répondre en respectant exactement le schéma SortieLLM
    # Qwen produit parfois (~1 appel sur 20, au hasard) un appel d'outil mal formé
    # que Groq rejette (400 "tool_use_failed") : on réessaie, ça passe en général.
    llm_structure = llm.with_structured_output(SortieLLM).with_retry(stop_after_attempt=4)

    async def rechercher(etat: Etat) -> Etat:
        requete = f"{etat['titre']}\n{etat['corps'][:1000]}"
        docs, issues = await asyncio.gather(
            appeler_outil(session, "chercher_documentation",
                          {"question": f"{etat['titre']}\n{etat['corps'][:500]}", "nb_resultats": 5}),
            appeler_outil(session, "chercher_issues_similaires",
                          {"texte": requete, "nb_resultats": 5}),
        )
        return {"docs": docs, "issues": issues}

    async def rediger(etat: Etat) -> Etat:
        message = prompts.UTILISATEUR.format(
            titre=etat["titre"],
            corps=etat["corps"][:TAILLE_MAX_ISSUE] or "(vide)",
            docs=prompts.formater_docs(etat["docs"]),
            issues=prompts.formater_issues(etat["issues"]),
        )
        sortie = await llm_structure.ainvoke([("system", prompts.SYSTEME), ("user", message)])
        return {"sortie_llm": sortie}

    async def verifier(etat: Etat) -> Etat:
        return {"fiche": construire_fiche(etat["sortie_llm"], etat["docs"], etat["issues"])}

    graphe = StateGraph(Etat)
    graphe.add_node("rechercher", rechercher)
    graphe.add_node("rediger", rediger)
    graphe.add_node("verifier", verifier)
    graphe.add_edge(START, "rechercher")
    graphe.add_edge("rechercher", "rediger")
    graphe.add_edge("rediger", "verifier")
    graphe.add_edge("verifier", END)
    return graphe.compile()


@asynccontextmanager
async def agent_triage():
    """Ouvre la connexion au serveur MCP et fournit une fonction trier(titre, corps).

    Usage :
        async with agent_triage() as trier:
            fiche = await trier("titre", "texte")
    """
    params = StdioServerParameters(command=sys.executable, args=["-m", "mcp_server.server"],
                                   cwd=str(config.RACINE))
    async with stdio_client(params) as (lecture, ecriture):
        async with ClientSession(lecture, ecriture) as session:
            await session.initialize()
            graphe = construire_graphe(session)

            async def trier(titre: str, corps: str) -> FicheTriage:
                etat = await graphe.ainvoke({"titre": titre, "corps": corps or ""})
                return etat["fiche"]

            yield trier