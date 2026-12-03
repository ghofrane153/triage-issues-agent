"""Page de démonstration Streamlit de l'assistant de triage.

Elle appelle l'API FastAPI (POST /triage) : la démo et l'agent restent séparés,
comme dans une vraie application (front-end / back-end).

Lancement (2 terminaux) :
    uv run uvicorn api.main:app --port 8000
    uv run streamlit run demo/app.py
"""

import time

import httpx
import streamlit as st

LIBELLES_CATEGORIES = {
    "bug": "🐞 Bug",
    "feature_request": "✨ Demande de fonctionnalité",
    "question": "❓ Question",
    "documentation": "📚 Documentation",
    "autre": "🗂️ Autre",
}
LIBELLES_INFOS = {
    "version_fastapi": "Version de FastAPI",
    "version_python": "Version de Python",
    "code_reproductible": "Code minimal qui reproduit le problème",
    "message_erreur": "Message d'erreur / traceback complet",
    "etapes_reproduction": "Étapes pour reproduire",
    "comportement_attendu": "Comportement attendu vs obtenu",
    "environnement": "Environnement (OS, serveur, versions des dépendances)",
    "cas_usage": "Cas d'usage (à quoi servirait la fonctionnalité)",
}
EXEMPLES = {
    "— écrire ma propre issue —": ("", ""),
    "Upload de fichier en erreur 422": (
        "File upload returns 422 error",
        "When I try to upload a file to my endpoint I always get a 422 Unprocessable Entity. "
        "I followed the tutorial. What am I doing wrong?",
    ),
    "Tâche de fond non exécutée": (
        "Background tasks not executed when I raise HTTPException",
        "I add a background task then raise HTTPException(404). The task never runs.",
    ),
    "Demande de fonctionnalité": (
        "Support for rate limiting out of the box",
        "It would be great to have a built-in rate limiter dependency, because every project "
        "re-implements it with Redis.",
    ),
}

st.set_page_config(page_title="Triage d'issues FastAPI", page_icon="🧭", layout="wide")
st.title("🧭 Assistant de triage d'issues FastAPI")
st.caption("Agent LangGraph + serveur MCP + RAG (FAISS) — chaque source citée est vérifiée par le code.")

# ---------- Barre latérale : connexion à l'API ---------------------------------
with st.sidebar:
    url_api = st.text_input("URL de l'API", "http://localhost:8000")
    try:
        ok = httpx.get(f"{url_api}/health", timeout=3).status_code == 200
    except httpx.HTTPError:
        ok = False
    if ok:
        st.success("API connectée")
    else:
        st.error("API injoignable : lance uvicorn")
    st.markdown("**Architecture**\n\n1. Recherche (outils MCP)\n2. Rédaction (LLM, sortie Pydantic)\n"
                "3. Vérification (citations, règles métier, informations déjà présentes)")

# ---------- Saisie de l'issue ---------------------------------------------------
exemple = st.selectbox("Exemple", list(EXEMPLES))
titre_defaut, corps_defaut = EXEMPLES[exemple]
titre = st.text_input("Titre de l'issue", titre_defaut)
corps = st.text_area("Description", corps_defaut, height=180)

if st.button("Trier l'issue", type="primary", disabled=not (ok and len(titre) >= 3)):
    with st.spinner("L'agent cherche dans la doc et les anciennes issues…"):
        debut = time.perf_counter()
        try:
            reponse = httpx.post(f"{url_api}/triage", json={"titre": titre, "corps": corps}, timeout=120)
            reponse.raise_for_status()
        except httpx.HTTPStatusError as e:
            st.error(f"Erreur de l'API ({e.response.status_code}) : {e.response.text[:300]}")
            st.stop()
        except httpx.HTTPError as e:
            st.error(f"API injoignable : {e}")
            st.stop()
    fiche, duree = reponse.json(), time.perf_counter() - debut

    # ---------- Affichage de la fiche ------------------------------------------
    col1, col2 = st.columns([1, 2])
    with col1:
        st.metric("Catégorie", LIBELLES_CATEGORIES.get(fiche["categorie"], fiche["categorie"]))
        st.caption(f"Traité en {duree:.1f} s")
    with col2:
        st.markdown(f"**Résumé** — {fiche['resume']}")
        st.markdown(f"**Pourquoi cette catégorie** — {fiche['justification_categorie']}")

    st.subheader("📝 Informations à demander à l'auteur")
    if fiche["informations_manquantes"]:
        for info in fiche["informations_manquantes"]:
            st.markdown(f"- {LIBELLES_INFOS.get(info, info)}")
    else:
        st.markdown("_Rien à demander : l'issue est complète._")

    col3, col4 = st.columns(2)
    with col3:
        st.subheader("🔗 Issues similaires")
        for i in fiche["issues_similaires"] or []:
            st.markdown(f"- [#{i['numero']} {i['titre']}]({i['url']})  \n  _{i['raison']}_")
        if not fiche["issues_similaires"]:
            st.markdown("_Aucune issue suffisamment proche._")
    with col4:
        st.subheader("📚 Documentation utile")
        for p in fiche["passages_documentation"] or []:
            st.markdown(f"- [{p['section']}]({p['url']})  \n  `{p['fichier']}` — _{p['raison']}_")
        if not fiche["passages_documentation"]:
            st.markdown("_Aucun passage pertinent._")

    if fiche.get("citations_rejetees"):
        st.warning(f"Le garde-fou a supprimé {len(fiche['citations_rejetees'])} source(s) inventée(s) "
                   f"par le LLM : {', '.join(fiche['citations_rejetees'])}")

    with st.expander("Voir la fiche JSON brute"):
        st.json(fiche)