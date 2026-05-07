# Mode d'Emploi — Africa Platform API

Ce projet a été transformé en API FastAPI pour permettre une gestion automatisée et visuelle de la collecte et de l'analyse des données financières africaines.

## 🚀 1. Lancer l'API

Depuis la racine du projet (`africa_platform`), exécutez :

```powershell
# Activer l'environnement
.\africa_venv\Scripts\activate

# Lancer le serveur API
python src/api.py
```

L'API sera disponible sur : **http://localhost:8000**
La documentation interactive (Swagger) sur : **http://localhost:8000/docs**

---

## 🛠 2. Utilisation via les Endpoints

### A. Vérifier l'état de la base
*   **URL** : `GET /stats`
*   **But** : Voir combien de lignes sont réellement insérées dans Docker.

### B. Lancer une collecte et insertion
*   **URL** : `POST /collect/{source}`
*   **Sources valides** : `worldbank`, `fcs`, `openbb`, `all`
*   **Note** : Cela tourne en arrière-plan. Vous pouvez vérifier l'avancement avec `GET /collect/status/{source}`.

### C. Récupérer le rapport PDF
*   **URL** : `GET /report`
*   **But** : Télécharger directement le dernier rapport d'analyse généré.

---

## 🏗 3. Rappel Architecture

1.  **Base de données** : Docker (port 5433). Si l'API ne démarre pas, vérifiez `docker ps`.
2.  **Modèles** : Situés dans `src/models.py` (Suivi `source` et `updated_at` inclus).
3.  **Logs** : Regardez la console pendant les collectes pour voir les messages `Inséré X lignes en BDD`.

---

## ⚠️ Résolution de Problèmes

- **La base est vide ?** : Lancez un `POST` sur `/collect/worldbank`. Attendez 30s. Vérifiez `/stats`.
- **Erreur OpenBB ?** : Assurez-vous que l'environnement `africa_venv` est bien activé avant de lancer `api.py`.
