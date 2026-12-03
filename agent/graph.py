"""Agent de triage (version 1) : un graphe LangGraph à étapes fixes.

    START -> rechercher -> rediger -> verifier -> END

- rechercher : appelle les outils MCP (doc + issues similaires) en parallèle
- rediger    : le LLM (Groq, config.MODELE_PRINCIPAL) produit une SortieLLM validée par Pydantic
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

from langchain_core.runnables import RunnableLambda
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
    tokens: dict           # {"entree": …, "sortie": …, "total": …} de l'appel au LLM
    fiche: FicheTriage


async def appeler_outil(session: ClientSession, nom: str, arguments: dict) -> list[dict]:
    """Appelle un outil MCP et renvoie la liste 'resultats' (JSON)."""
    resultat = await session.call_tool(nom, arguments)
    if resultat.isError:
        raise RuntimeError(f"Outil {nom} en erreur : {resultat.content[0].text}")
    return json.loads(resultat.content[0].text)["resultats"]


def parametres_llm(modele: str | None = None, reasoning_effort: str | None = None) -> dict:
    """Paramètres passés à ChatGroq. Source unique : sert aussi à la clé du cache d'évaluation.

    reasoning_effort n'est ajouté que s'il est défini (sinon Groq garde sa valeur par défaut).
    """
    effort = reasoning_effort if reasoning_effort is not None else config.REASONING_EFFORT
    params = {"model": modele or config.MODELE_PRINCIPAL, "temperature": config.TEMPERATURE,
              "reasoning_format": "hidden"}
    if effort is not None:
        params["reasoning_effort"] = effort
    return params


def compter_tokens(message) -> dict:
    """Lit usage_metadata du message brut renvoyé par le LLM (0 si absent)."""
    usage = getattr(message, "usage_metadata", None) or {}
    entree, sortie = usage.get("input_tokens", 0), usage.get("output_tokens", 0)
    return {"entree": entree, "sortie": sortie, "total": usage.get("total_tokens", entree + sortie)}


def extraire_sortie(resultat: dict) -> tuple[SortieLLM, dict]:
    """Traite la réponse de with_structured_output(include_raw=True).

    resultat = {"raw": message brut, "parsed": SortieLLM | None, "parsing_error": … | None}.
    Renvoie (sortie validée, tokens) ; lève une erreur si le parsing a échoué
    (comme avant include_raw), ce qui déclenche un nouvel essai.
    """
    if resultat.get("parsing_error") is not None or resultat.get("parsed") is None:
        raise ValueError(f"Sortie du LLM invalide : {resultat.get('parsing_error')}")
    return resultat["parsed"], compter_tokens(resultat["raw"])


def construire_graphe(session: ClientSession, llm=None, modele: str | None = None,
                      reasoning_effort: str | None = None):
    """Construit le graphe. La session MCP est ouverte une seule fois par l'appelant.

    modele : identifiant Groq à utiliser (par défaut config.MODELE_PRINCIPAL).
    reasoning_effort : effort de raisonnement (par défaut config.REASONING_EFFORT).
    """
    if llm is None:
        llm = ChatGroq(**parametres_llm(modele, reasoning_effort), max_retries=3)
    # Le LLM doit répondre en respectant exactement le schéma SortieLLM.
    # include_raw=True garde aussi le message brut, qui contient le nombre de tokens.
    # Le LLM produit parfois (~1 appel sur 20, au hasard) un appel d'outil mal formé
    # que Groq rejette (400 "tool_use_failed") : on réessaie, ça passe en général.
    # Le retry englobe extraire_sortie, donc une sortie mal parsée est aussi réessayée.
    # (Les tokens des essais ratés ne sont pas comptés : seul le dernier appel l'est.)
    llm_structure = (llm.with_structured_output(SortieLLM, include_raw=True)
                     | RunnableLambda(extraire_sortie)).with_retry(stop_after_attempt=4)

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
        sortie, tokens = await llm_structure.ainvoke(
            [("system", prompts.SYSTEME), ("user", message)])
        return {"sortie_llm": sortie, "tokens": tokens}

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
async def agent_triage(modele: str | None = None, reasoning_effort: str | None = None):
    """Ouvre la connexion au serveur MCP et fournit une fonction trier(titre, corps).

    Usage :
        async with agent_triage() as trier:                      # config.MODELE_PRINCIPAL
            fiche = await trier("titre", "texte")
            fiche, tokens = await trier("titre", "texte", avec_tokens=True)  # pour les évals
        async with agent_triage("qwen/qwen3.8-27b", "none") as trier:  # autre modèle Groq
            ...
    """
    params = StdioServerParameters(command=sys.executable, args=["-m", "mcp_server.server"],
                                   cwd=str(config.RACINE))
    async with stdio_client(params) as (lecture, ecriture):
        async with ClientSession(lecture, ecriture) as session:
            await session.initialize()
            graphe = construire_graphe(session, modele=modele, reasoning_effort=reasoning_effort)

            async def trier(titre: str, corps: str, avec_tokens: bool = False):
                etat = await graphe.ainvoke({"titre": titre, "corps": corps or ""})
                if avec_tokens:
                    return etat["fiche"], etat["tokens"]
                return etat["fiche"]

            yield trier