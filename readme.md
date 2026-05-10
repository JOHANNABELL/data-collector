# Rapport d'Analyse Post-Mortem — Africa Platform

Ce document détaille les causes techniques et logiques des échecs rencontrés lors de l'intégration de Mansa Markets et de l'extension de la plateforme.

## 1. Identification des Erreurs et Diagnostics

### A. Non-enregistrement des données en BDD
Le problème est multifactoriel et touche plusieurs couches du pipeline :

1.  **Régression dans `main_analysis.py`** : Lors de la dernière mise à jour massive du fichier, le bloc de nettoyage pour **FCS API** et une partie d'**OpenBB (Forex)** a été accidentellement omis dans la fonction `cmd_clean`. Résultat : les données étaient collectées et archivées en JSON, mais jamais passées au nettoyeur ni insérées en BDD.
2.  **Échec de `MansaCollector`** : L'absence de la clé `MANSA_API_KEY` dans le fichier `.env` entraînait des retours vides de l'API. Le nettoyeur recevait un DataFrame vide, d'où le log `Inséré Mansa Prices: 0 lignes`.
3.  **Erreurs Fatales d'Exécution** : Des `NameError` (`List`, `date`) et `AttributeError` (`fillna` sur un booléen) ont interrompu le script `main_analysis.py` avant qu'il ne puisse terminer le cycle de nettoyage pour tous les indicateurs.

### B. Incohérences World Bank (Indicateurs et Unités)
Le nettoyeur `clean_worldbank` dans `cleaner.py` souffrait d'un manque de précision logique :
- **Mapping incomplet** : La fonction n'extrayait que la valeur brute, l'année et le pays. Elle ignorait les champs `indicator.value` (le nom complet), `unit`, `frequency` et `obs_status` pourtant présents dans le JSON source.
- **Dénomination générique** : Au lieu d'utiliser le nom officiel (ex: "Inflation, consumer prices (annual %)"), le code se contentait du code technique (ex: `FP.CPI.TOTL.ZG`), rendant les rapports moins lisibles.

### C. Rate Limiting FCS
Le collecteur FCS ne comportait aucun délai entre les requêtes vers différents terminaux (forex, stocks, indices). Bien que géré par `httpx`, l'enchaînement rapide provoquait des échecs de réponse ou des résultats tronqués non enregistrés.

## 2. Analyse des Causes (Le "Pourquoi ?")

1.  **Complexité de la Migration** : Le passage de 14 à 20 tables avec des types de données variés (hypertables, logs, statuts) a introduit une entropie importante dans la logique de mapping.
2.  **Manque de Modularité dans `cmd_clean`** : La fonction `cmd_clean` était devenue trop monolithique, facilitant l'oubli de certaines sources lors des refactorisations.
3.  **Incertitude sur le Schéma Source** : La structure des retours World Bank (liste imbriquée `[metadata, records]`) a été simplifiée à l'excès dans le code de nettoyage, perdant ainsi la richesse des métadonnées (unités, noms).

## 3. Précisions Logiques Requises pour la Remédiation

Pour corriger durablement ces problèmes, les ajustements suivants sont appliqués :

| Problème | Précision Logique Apportée |
| :--- | :--- |
| **World Bank Names** | Extraction dynamique via `rec['indicator']['value']` au lieu d'un mapping statique. |
| **Missing Fields** | Ajout systématique des champs `unit`, `frequency`, `obs_status` dans le DataFrame de sortie. |
| **FCS Rate Limit** | Implémentation d'un `asyncio.sleep(1.0)` entre chaque appel de route. |
| **Robustesse Nettoyage** | Utilisation de `pd.Series` pour les colonnes par défaut afin d'éviter les `AttributeError` sur `fillna`. |
| **Intégrité `cmd_clean`** | Restauration et isolation des blocs de nettoyage pour chaque source (Mansa, WB, OpenBB, FCS). |

## 4. État de la Base de Données (Impacté)

- **MacroIndicator** : Présence de lignes avec `indicator_name` NULL ou codes techniques. Nécessite un re-run avec nettoyage complet.
- **PriceDaily / FxRate** : Données Mansa et FCS manquantes ou incomplètes.
- **WbPublicationLog** : Fonctionnel mais non alimenté pour les indicateurs ayant échoué lors du nettoyage.
