# Guide d'annotation

Pour chaque issue, lire le titre et le corps (ouvrir l'URL si besoin), puis remplir :

## categorie_attendue (une seule)

| Catégorie       | Quand                                                            |
| --------------- | ---------------------------------------------------------------- |
| bug             | FastAPI se comporte mal (erreur, régression, résultat incorrect) |
| feature_request | demande d'un nouveau comportement ou d'une amélioration          |
| question        | l'auteur demande comment faire ; le problème vient de son usage  |
| documentation   | erreur, manque ou amélioration de la documentation               |
| autre           | spam, alerte automatique, traduction, hors sujet                 |

En cas de doute bug / question : si le comportement est conforme à la doc → question.

## informations_manquantes_attendues

Ne lister une information que si elle est (1) utile pour CETTE catégorie et (2) absente.

- bug : version_fastapi, version_python, environnement, code_reproductible,
  message_erreur (seulement si une erreur est évoquée), etapes_reproduction,
  comportement_attendu
- question : code_reproductible (si on ne peut pas aider sans voir le code)
- feature_request : cas_usage (si le besoin n'est pas expliqué)
- documentation / autre : en général rien

Une issue complète → liste vide `[]`.

## note

Une phrase si le cas est ambigu (utile pour analyser les erreurs de l'agent).

## Règles précisées pendant l'annotation

- Comportement conforme à la doc, ou erreur d'utilisation → question (même si l'auteur parle de bug)
- Issue ouverte ou convertie par un mainteneur pour signaler un défaut → bug
- Amélioration interne (tests, typage, refactorisation) → feature_request
- Demande d'exemples ou de pages dans la doc → documentation ; traduction → autre
- Bug : version_fastapi et version_python demandées si absentes ;
  environnement seulement si la plateforme peut compter (déploiement, performance, OS)
- Un code qui reproduit le problème vaut "etapes_reproduction"
- Une erreur montrée uniquement en capture d'écran → message_erreur manquant
- Question : code_reproductible seulement si on ne peut pas répondre sans voir le code
