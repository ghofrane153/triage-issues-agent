"""Étape 7 : évaluation de non-régression de l'agent.

Lance l'agent sur les issues annotées (evals/dataset.json) et calcule :
  1. précision de la catégorie (taux de bonnes catégories)
  2. précision / rappel / F1 des informations manquantes
  3. validité des citations : chaque source citée existe-t-elle vraiment dans l'index,
     avec le même fichier / la même URL ? (+ taux de citations inventées par le LLM)
  4. fuite : l'agent ne doit jamais citer l'issue évaluée elle-même

Le script ÉCHOUE (code de sortie 1) si un score passe sous son seuil (config.py) :
c'est ce qui fera échouer GitHub Actions en cas de régression.

Pour économiser le quota Groq (200 000 tokens / jour) :
  - chaque cas terminé est mis en cache (evals/results/cache/) : une évaluation
    interrompue reprend où elle s'est arrêtée ; changer de prompt, de modèle ou de
    paramètres du LLM invalide le cache automatiquement (ils font partie de la clé) ;
  - on itère sur le jeu "dev" (30 cas) et on ne lance le jeu "test" (15 cas) qu'à la fin ;
  - les tokens consommés sont mesurés et rapportés.

Lancement :
    uv run python -m evals.run_eval                  # jeu dev (30 cas)
    uv run python -m evals.run_eval --split test     # jeu test (15 cas) ; --split tout = 45
    uv run python -m evals.run_eval --limite 5       # test rapide sur 5 cas
    uv run python -m evals.run_eval --sans-cache     # tout relancer, sans réutiliser le cache
    uv run python -m evals.run_eval --reasoning-effort low   # moins de raisonnement
    uv run python -m evals.run_eval --modele qwen/qwen3.8-27b      # autre modèle Groq
      (utile quand le quota journalier du modèle principal est épuisé : chaque modèle
       a son propre quota ; ses scores ne sont PAS comparables à ceux du modèle principal,
       et son rapport n'écrase pas dernier_rapport.json)
"""

import argparse
import asyncio
import hashlib
import json
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime

import config
from agent import prompts
from agent.graph import TAILLE_MAX_ISSUE, agent_triage, parametres_llm

DOSSIER_RESULTATS = config.DOSSIER_EVALS / "results"
DOSSIER_CACHE = DOSSIER_RESULTATS / "cache"
SPLITS = ("dev", "test", "tout")


TOKENS_PAR_CAS = 3000  # estimation par défaut, avant toute mesure (prompt + sources + réponse)
MODELE_SECOURS = "qwen/qwen3.8-27b"  # suggéré quand le modèle principal est à court de quota


class QuotaEpuise(Exception):
    """Quota JOURNALIER Groq atteint : tous les cas suivants échoueraient aussi.

    Transporte les résultats des cas déjà terminés, pour ne pas les perdre.
    """

    def __init__(self, attente: str, resultats: list[dict]):
        super().__init__(attente)
        self.attente, self.resultats = attente, resultats


def est_quota_journalier(erreur: Exception) -> bool:
    texte = str(erreur)
    return "429" in texte and ("per day" in texte or "(TPD)" in texte or "(RPD)" in texte)


def delai_attente(erreur: Exception) -> str:
    """Extrait "Please try again in 1h2m3s" du message de Groq, si présent."""
    import re
    trouve = re.search(r"try again in ([\dhms.]+)", str(erreur))
    if not trouve:
        return "quelques heures"
    # "24m41.759999999s" -> "24m42s" : on arrondit les secondes
    return re.sub(r"([\d.]+)s$", lambda m: f"{round(float(m.group(1)))}s",
                  trouve.group(1).rstrip("."))


# ---------- Chargement --------------------------------------------------------------

def filtrer_split(cas: list[dict], split: str) -> list[dict]:
    """Garde les cas du jeu demandé ("dev", "test" ou "tout")."""
    if split not in SPLITS:
        raise ValueError(f"split inconnu : {split} (attendu : {', '.join(SPLITS)})")
    return cas if split == "tout" else [c for c in cas if c.get("split") == split]


def charger_dataset(split: str = "dev", limite: int | None = None) -> list[dict]:
    cas = json.loads((config.DOSSIER_EVALS / "dataset.json").read_text(encoding="utf-8"))
    cas = filtrer_split(cas, split)
    return cas[:limite] if limite else cas


def charger_index() -> tuple[dict, dict]:
    """Métadonnées de l'index (versionnées dans Git) : la référence des sources existantes."""
    def lire(nom: str) -> dict:
        elements = json.loads((config.DOSSIER_INDEX / f"{nom}.json").read_text(encoding="utf-8"))
        return {e["id"]: e for e in elements}
    return lire("docs"), lire("issues")


# ---------- Cache des cas déjà évalués ------------------------------------------------

def cle_cache(numero: int, modele: str, reasoning_effort: str | None) -> str:
    """Empreinte de tout ce qui influence la réponse de l'agent pour une issue.

    Si l'un de ces éléments change (prompt, modèle, paramètres du LLM…), la clé change :
    l'ancien résultat n'est plus trouvé, donc le cas est relancé automatiquement.
    """
    contenu = {
        "numero": numero,
        "version_prompt": prompts.VERSION_PROMPT,
        "prompt_systeme": prompts.SYSTEME,
        "prompt_utilisateur": prompts.UTILISATEUR,
        "parametres_llm": parametres_llm(modele, reasoning_effort),
        "taille_max_issue": TAILLE_MAX_ISSUE,
    }
    texte = json.dumps(contenu, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(texte.encode("utf-8")).hexdigest()[:24]


def lire_cache(cle: str, dossier=None) -> dict | None:
    """Résultat enregistré pour cette clé, ou None (absent ou fichier illisible)."""
    fichier = (dossier or DOSSIER_CACHE) / f"{cle}.json"
    try:
        return json.loads(fichier.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def ecrire_cache(cle: str, donnees: dict, dossier=None) -> None:
    """Enregistre le résultat d'un cas réussi (les erreurs ne sont jamais mises en cache)."""
    dossier = dossier or DOSSIER_CACHE
    dossier.mkdir(parents=True, exist_ok=True)
    temporaire = dossier / f"{cle}.json.tmp"
    temporaire.write_text(json.dumps(donnees, ensure_ascii=False, indent=2), encoding="utf-8")
    temporaire.replace(dossier / f"{cle}.json")  # écriture atomique : pas de fichier à moitié écrit


# ---------- Exécution de l'agent ----------------------------------------------------

def afficher_cas(n: int, total: int, c: dict, fiche: dict | None, erreur: str | None,
                 duree: float, tokens: dict, source: str) -> None:
    etat = fiche["categorie"] if fiche else f"ERREUR ({erreur[:60]})"
    print(f"  {n}/{total} #{c['numero']:<6} attendu={c['categorie_attendue']:<16} "
          f"obtenu={etat}  ({duree:.1f} s, {tokens.get('total', 0)} tokens{source})")


async def executer(cas: list[dict], pause: float, modele: str,
                   reasoning_effort: str | None = None, utiliser_cache: bool = True) -> list[dict]:
    """Lance l'agent sur chaque cas. Une erreur sur un cas est notée, pas fatale.

    Les cas présents dans le cache sont repris sans appeler le LLM. Avec
    utiliser_cache=False, tout est relancé (et le cache est réécrit).
    """
    resultats = []
    a_lancer = []  # cas absents du cache : (position, cas, clé)
    for n, c in enumerate(cas, start=1):
        cle = cle_cache(c["numero"], modele, reasoning_effort)
        en_cache = lire_cache(cle) if utiliser_cache else None
        if en_cache is None:
            a_lancer.append((n, c, cle))
            continue
        resultats.append({"cas": c, "fiche": en_cache["fiche"], "erreur": None,
                          "duree": en_cache["duree"], "tokens": en_cache["tokens"],
                          "depuis_cache": True})
        afficher_cas(n, len(cas), c, en_cache["fiche"], None, en_cache["duree"],
                     en_cache["tokens"], ", cache")
    if resultats:
        print(f"  -> {len(resultats)} cas repris du cache, {len(a_lancer)} à lancer")
    if not a_lancer:
        return resultats  # tout est en cache : inutile de démarrer l'agent

    async with agent_triage(modele, reasoning_effort) as trier:
        for i, (n, c, cle) in enumerate(a_lancer, start=1):
            debut = time.perf_counter()
            try:
                fiche, tokens = await trier(c["titre"], c["corps"], avec_tokens=True)
                fiche, erreur = fiche.model_dump(), None
            except Exception as e:  # sortie invalide… : compté comme un échec
                if est_quota_journalier(e):
                    # Inutile de continuer : les cas suivants échoueraient tous.
                    # On remonte les résultats déjà obtenus pour un rapport partiel
                    # (ils sont aussi en cache : la prochaine exécution reprendra ici).
                    raise QuotaEpuise(delai_attente(e), resultats) from e
                fiche, erreur, tokens = None, f"{type(e).__name__}: {str(e)[:200]}", {}
            duree = time.perf_counter() - debut
            if fiche is not None:
                ecrire_cache(cle, {"numero": c["numero"], "modele": modele,
                                   "version_prompt": prompts.VERSION_PROMPT,
                                   "reasoning_effort": reasoning_effort,
                                   "fiche": fiche, "duree": duree, "tokens": tokens})
            afficher_cas(n, len(cas), c, fiche, erreur, duree, tokens, "")
            resultats.append({"cas": c, "fiche": fiche, "erreur": erreur, "duree": duree,
                              "tokens": tokens, "depuis_cache": False})
            if i < len(a_lancer):
                await asyncio.sleep(pause)  # respecte le quota gratuit de Groq
    # Remet les cas dans l'ordre du dataset (cache et nouveaux cas mélangés)
    ordre = {c["numero"]: i for i, c in enumerate(cas)}
    return sorted(resultats, key=lambda r: ordre[r["cas"]["numero"]])


# ---------- Métriques ---------------------------------------------------------------

def verifier_citations(fiche: dict, docs: dict, issues: dict) -> tuple[int, list[str]]:
    """Renvoie (nb de citations, liste des citations invalides)."""
    invalides = []
    for p in fiche["passages_documentation"]:
        ref = docs.get(p["id"])
        if ref is None or ref.get("fichier") != p["fichier"] or ref.get("url") != p["url"]:
            invalides.append(p["id"])
    for i in fiche["issues_similaires"]:
        ref = issues.get(i["id"])
        if ref is None or ref.get("url") != i["url"]:
            invalides.append(i["id"])
    nb = len(fiche["passages_documentation"]) + len(fiche["issues_similaires"])
    return nb, invalides


def ratio(a: float, b: float) -> float:
    return a / b if b else 1.0  # rien à prédire et rien prédit = parfait


def calculer(resultats: list[dict], docs: dict, issues: dict) -> tuple[dict, list[dict]]:
    n = len(resultats)
    bonnes_categories = vp = fp = fn = 0
    nb_citations = nb_rejetees_llm = 0
    invalides, fuites, erreurs = [], [], 0
    tokens_total = nb_mesures = nb_depuis_cache = 0
    confusion = defaultdict(Counter)
    details = []

    for r in resultats:
        cas, fiche = r["cas"], r["fiche"]
        attendues = set(cas["informations_manquantes_attendues"])
        tokens = r.get("tokens") or {}
        if tokens:
            tokens_total += tokens.get("total", 0)
            nb_mesures += 1
        nb_depuis_cache += bool(r.get("depuis_cache"))
        if fiche is None:  # échec de l'agent : tout est faux pour ce cas
            erreurs += 1
            fn += len(attendues)
            confusion[cas["categorie_attendue"]]["ERREUR"] += 1
            details.append({"numero": cas["numero"], "erreur": r["erreur"]})
            continue

        # 1. Catégorie
        ok = fiche["categorie"] == cas["categorie_attendue"]
        bonnes_categories += ok
        confusion[cas["categorie_attendue"]][fiche["categorie"]] += 1

        # 2. Informations manquantes (comparaison d'ensembles)
        predites = set(fiche["informations_manquantes"])
        vp += len(predites & attendues)
        fp += len(predites - attendues)
        fn += len(attendues - predites)

        # 3. Citations
        nb, inv = verifier_citations(fiche, docs, issues)
        nb_citations += nb
        invalides += inv
        nb_rejetees_llm += len(fiche["citations_rejetees"])

        # 4. Fuite : l'issue évaluée citée comme "similaire"
        if any(i["numero"] == cas["numero"] for i in fiche["issues_similaires"]):
            fuites.append(cas["numero"])

        details.append({
            "numero": cas["numero"], "url": cas["url"],
            "categorie_attendue": cas["categorie_attendue"], "categorie_obtenue": fiche["categorie"],
            "categorie_ok": ok,
            "infos_en_trop": sorted(predites - attendues),
            "infos_oubliees": sorted(attendues - predites),
            "citations_invalides": inv, "citations_rejetees_llm": fiche["citations_rejetees"],
            "duree_s": round(r["duree"], 1),
            "tokens": tokens,
        })

    precision_infos, rappel_infos = ratio(vp, vp + fp), ratio(vp, vp + fn)
    scores = {
        "nb_cas": n,
        "nb_erreurs_agent": erreurs,
        "precision_categorie": round(ratio(bonnes_categories, n), 3),
        "precision_infos_manquantes": round(precision_infos, 3),
        "rappel_infos_manquantes": round(rappel_infos, 3),
        "f1_infos_manquantes": round(ratio(2 * precision_infos * rappel_infos,
                                           precision_infos + rappel_infos), 3),
        "nb_citations": nb_citations,
        "taux_citations_valides": round(ratio(nb_citations - len(invalides), nb_citations), 3),
        "nb_citations_inventees_par_llm": nb_rejetees_llm,
        "nb_fuites": len(fuites),
        "duree_moyenne_s": round(sum(r["duree"] for r in resultats) / max(n, 1), 1),
        # Tokens des appels au LLM (cas repris du cache compris : coût d'un run complet)
        "tokens_total": tokens_total,
        "tokens_moyens_par_cas": round(tokens_total / nb_mesures) if nb_mesures else 0,
        "nb_cas_depuis_cache": nb_depuis_cache,
        "matrice_confusion": {k: dict(v) for k, v in confusion.items()},
    }
    return scores, details


# ---------- Seuils et rapport -------------------------------------------------------

def verifier_seuils(scores: dict) -> list[str]:
    regles = [
        ("precision_categorie", config.SEUIL_PRECISION_CATEGORIE),
        ("precision_infos_manquantes", config.SEUIL_PRECISION_INFOS_MANQUANTES),
        ("rappel_infos_manquantes", config.SEUIL_RAPPEL_INFOS_MANQUANTES),
        ("taux_citations_valides", config.SEUIL_CITATIONS_VALIDES),
    ]
    echecs = [f"{nom} = {scores[nom]:.2f} < seuil {seuil:.2f}"
              for nom, seuil in regles if scores[nom] < seuil]
    if scores["nb_fuites"] > 0:
        echecs.append(f"{scores['nb_fuites']} fuite(s) : issue évaluée citée comme similaire")
    if scores["nb_erreurs_agent"] > config.MAX_ERREURS_AGENT:
        echecs.append(f"{scores['nb_erreurs_agent']} erreurs de l'agent > {config.MAX_ERREURS_AGENT}")
    return echecs


def afficher(scores: dict, echecs: list[str], partiel: bool = False) -> None:
    print("\n=== Résultats ===")
    print(f"Cas évalués                  : {scores['nb_cas']} (erreurs agent : {scores['nb_erreurs_agent']})")
    print(f"Précision catégorie          : {scores['precision_categorie']:.0%}")
    print(f"Infos manquantes  précision  : {scores['precision_infos_manquantes']:.0%}")
    print(f"                  rappel     : {scores['rappel_infos_manquantes']:.0%}")
    print(f"                  F1         : {scores['f1_infos_manquantes']:.0%}")
    print(f"Citations valides            : {scores['taux_citations_valides']:.0%} "
          f"sur {scores['nb_citations']} (inventées puis supprimées : {scores['nb_citations_inventees_par_llm']})")
    print(f"Fuites                       : {scores['nb_fuites']}")
    print(f"Durée moyenne                : {scores['duree_moyenne_s']} s")
    print(f"Tokens                       : {scores['tokens_total']} au total, "
          f"{scores['tokens_moyens_par_cas']} par cas "
          f"({scores['nb_cas_depuis_cache']} cas repris du cache)")
    print("\nMatrice de confusion (attendu -> obtenu) :")
    for attendu, obtenus in sorted(scores["matrice_confusion"].items()):
        print(f"  {attendu:<16} {dict(obtenus)}")
    if partiel:  # les seuils ne valent que sur l'évaluation complète
        print("\n⚠ Évaluation PARTIELLE : seuils non vérifiés"
              + (f" (indicatif : {len(echecs)} sous le seuil)" if echecs else ""))
        return
    print("\n" + ("❌ ÉCHEC :\n  " + "\n  ".join(echecs) if echecs else "✅ Tous les seuils sont respectés"))


def est_reference(modele: str, split: str, limite: int | None,
                  reasoning_effort: str | None) -> bool:
    """dernier_rapport.json n'est écrit que pour le run de référence :
    modèle principal, jeu dev complet, effort de raisonnement de config.py."""
    return (modele == config.MODELE_PRINCIPAL and split == "dev" and not limite
            and reasoning_effort == config.REASONING_EFFORT)


def sauvegarder(scores: dict, details: list[dict], echecs: list[str], modele: str,
                partiel: bool = False, split: str = "dev", limite: int | None = None,
                reasoning_effort: str | None = None) -> None:
    rapport = {"date": datetime.now().isoformat(timespec="seconds"),
               "modele": modele, "reasoning_effort": reasoning_effort,
               "version_prompt": prompts.VERSION_PROMPT, "split": split, "limite": limite,
               "partiel": partiel, "scores": scores, "echecs": echecs, "details": details}
    DOSSIER_RESULTATS.mkdir(parents=True, exist_ok=True)
    texte = json.dumps(rapport, ensure_ascii=False, indent=2)
    horodate = datetime.now().strftime("%Y%m%d-%H%M%S")
    nom = f"rapport-{horodate}-{modele.replace('/', '_')}-{split}"
    if reasoning_effort is not None:
        nom += f"-effort_{reasoning_effort}"
    if partiel:
        # Évaluation interrompue : jamais utilisée comme référence
        nom += "-partiel"
    elif est_reference(modele, split, limite, reasoning_effort):
        (DOSSIER_RESULTATS / "dernier_rapport.json").write_text(texte, encoding="utf-8")
    fichier = DOSSIER_RESULTATS / f"{nom}.json"
    fichier.write_text(texte, encoding="utf-8")
    print(f"\nRapport détaillé : {fichier}")


def arreter_sur_quota(quota: QuotaEpuise, cas: list[dict], docs: dict, issues: dict,
                      modele: str, split: str, limite: int | None,
                      reasoning_effort: str | None) -> None:
    """Quota journalier épuisé : rapport PARTIEL des cas terminés, puis sortie (code 2)."""
    faits = quota.resultats
    par_cas = TOKENS_PAR_CAS
    if faits:
        print(f"\n=== Résultats PARTIELS : {len(faits)}/{len(cas)} cas terminés ===")
        scores, details = calculer(faits, docs, issues)
        afficher(scores, verifier_seuils(scores), partiel=True)
        sauvegarder(scores, details, verifier_seuils(scores), modele, partiel=True,
                    split=split, limite=limite, reasoning_effort=reasoning_effort)
        par_cas = scores["tokens_moyens_par_cas"] or TOKENS_PAR_CAS  # mesure réelle si dispo
    autre = MODELE_SECOURS if modele == config.MODELE_PRINCIPAL else config.MODELE_PRINCIPAL
    restants = len(cas) - len(faits)
    tokens = f"{restants * par_cas:,}".replace(",", " ")  # 135000 -> "135 000"
    sys.exit(
        f"\n⛔ Quota JOURNALIER Groq épuisé pour {modele} (200 000 tokens / 24 h glissantes) "
        f"après {len(faits)}/{len(cas)} cas.\n"
        f"{'Rapport partiel enregistré ci-dessus' if faits else 'Aucun rapport écrit'} ; "
        f"dernier_rapport.json n'est pas modifié.\n"
        + (f"Les {len(faits)} cas terminés sont en cache : relance la MÊME commande plus tard, "
           f"elle reprendra aux {restants} cas restants (~{tokens} tokens).\n" if faits else
           f"Relance la même commande plus tard : chaque cas terminé est mis en cache, donc "
           f"rien n'est perdu si le quota s'épuise à nouveau (~{tokens} tokens au total).\n")
        + f"Groq indique {quota.attente} avant le prochain appel possible "
        f"(le quota se libère sur 24 h glissantes). En attendant, un autre modèle a son "
        f"propre quota : uv run python -m evals.run_eval --modele {autre}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Évaluation de non-régression de l'agent")
    parser.add_argument("--limite", type=int, help="n'évaluer que les N premiers cas")
    parser.add_argument("--pause", type=float, default=3.0, help="secondes entre deux cas")
    parser.add_argument("--modele", default=config.MODELE_PRINCIPAL,
                        help=f"modèle Groq de l'agent (défaut : {config.MODELE_PRINCIPAL})")
    parser.add_argument("--split", choices=SPLITS, default="dev",
                        help="jeu évalué : dev (défaut, pour itérer), test (vérification "
                             "finale) ou tout")
    parser.add_argument("--sans-cache", action="store_true",
                        help="relancer tous les cas sans réutiliser le cache")
    parser.add_argument("--reasoning-effort", default=config.REASONING_EFFORT,
                        help="effort de raisonnement envoyé à Groq (ex. none, low, medium, "
                             f"high ; défaut : {config.REASONING_EFFORT})")
    args = parser.parse_args()

    cas = charger_dataset(args.split, args.limite)
    if not cas:
        sys.exit(f"Aucun cas dans le jeu '{args.split}' de dataset.json (champ \"split\").")
    docs, issues = charger_index()
    print(f"Évaluation de l'agent sur {len(cas)} cas du jeu '{args.split}' "
          f"(modèle {args.modele}, reasoning_effort={args.reasoning_effort}, "
          f"prompt {prompts.VERSION_PROMPT}{', sans cache' if args.sans_cache else ''})")
    if args.modele != config.MODELE_PRINCIPAL:
        print(f"⚠ Modèle différent de MODELE_PRINCIPAL ({config.MODELE_PRINCIPAL}) : "
              "scores non comparables, dernier_rapport.json ne sera pas modifié.")
    resultats, quota = None, None
    try:
        resultats = asyncio.run(executer(cas, args.pause, args.modele, args.reasoning_effort,
                                         utiliser_cache=not args.sans_cache))
    except* QuotaEpuise as groupe:  # remonte enveloppée dans les TaskGroup de MCP/anyio
        erreur = groupe
        while isinstance(erreur, BaseExceptionGroup):  # groupes imbriqués -> vraie erreur
            erreur = erreur.exceptions[0]
        quota = erreur
    if quota is not None:
        arreter_sur_quota(quota, cas, docs, issues, args.modele, args.split, args.limite,
                          args.reasoning_effort)
    scores, details = calculer(resultats, docs, issues)
    echecs = verifier_seuils(scores)
    afficher(scores, echecs)
    sauvegarder(scores, details, echecs, args.modele, split=args.split, limite=args.limite,
                reasoning_effort=args.reasoning_effort)
    sys.exit(1 if echecs else 0)


if __name__ == "__main__":
    main()