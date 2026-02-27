#  Veille Appels d'Offres — Documentation
---

## Sommaire

1. [Architecture](#architecture)
2. [Installation](#installation)
3. [Utilisation](#utilisation)
4. [Sources & Scrapers](#sources--scrapers)
5. [Base de données](#base-de-données)
6. [Dashboard](#dashboard)
7. [Configuration des mots-clés](#configuration-des-mots-clés)
8. [Ajouter un nouveau scraper](#ajouter-un-nouveau-scraper)
9. [Référence des fichiers](#référence-des-fichiers)

---

## Architecture

```
proj_optim/
│
├── run_scrapers.py          # Lanceur principal
├── app.py                   # Dashboard Streamlit
├── db.py                    # Interface DuckDB
├── keywords.py              # Chargeur de mots-clés
├── keywords.json            # Mots-clés configurables
├── appels_offres.duckdb     # Base de données (générée automatiquement)
│
└── scrapers/
    ├── __init__.py          # Registre de tous les scrapers
    ├── base.py              # Classe abstraite BaseScraper
    ├── opco_atlas.py        
    ├── opco_mobilites.py    
    ├── opco_ep.py           
    ├── emarchespublics.py   
    ├── lopcommerce.py       
    ├── achatpublic.py      
    ├── marches_publics.py   
    ├── place.py             
    └── francemarches.py    
```

**Flux de données :**
```
Sites web → Scrapers Python → DuckDB → Streamlit Dashboard
```

---

## Installation

### Prérequis
- Python 3.11+
- pip

### Dépendances

```bash
pip install requests beautifulsoup4 lxml duckdb pandas streamlit
```

### Cloner le projet (depuis GitHub)

```bash
git clone https://github.com/Jscallen/proj_optim.git
cd proj_optim
```

---

## Utilisation

### Lancer tous les scrapers

```bash
python run_scrapers.py
```

### Lancer un scraper spécifique

```bash
python run_scrapers.py opco_atlas
python run_scrapers.py achatpublic
python run_scrapers.py francemarches
python run_scrapers.py place
```

> Les noms disponibles correspondent aux `TABLE_NAME` de chaque scraper (voir tableau des sources ci-dessous).

### Afficher les stats de la base sans scraper

```bash
python run_scrapers.py --stats
```

### Lancer le dashboard

```bash
streamlit run app.py
```

Accès via `http://localhost:8501`

---

## Sources & Scrapers

| Scraper | TABLE_NAME | URL source | Méthode | Statut |
|---|---|---|---|---|
| OPCO Atlas | `opco_atlas` | opco-atlas.fr | HTML statique | ✅ Actif |
| OPCO Mobilités | `opco_mobilites` | opcomobilites.fr | HTML statique (Typo3) | ✅ Actif |
| OPCO EP | `opco_ep` | opcoep.fr | Widget JS externe | ⚠️ 0 résultats (JS requis) |
| e-Marchés Publics | `emarchespublics` | e-marchespublics.com | POST AJAX + pagination | ✅ Actif |
| L'Opcommerce | `lopcommerce` | lopcommerce.com | Page unique, parsing blocs texte | ✅ Actif |
| achatpublic.com | `achatpublic` | achatpublic.com | POST formulaire, 2 passes (liste → fiche) | ✅ Actif |
| marches-publics.info | `marches_publics` | marches-publics.info | POST `/Annonces/lister` | ✅ Actif |
| PLACE (gouv.fr) | `place` | marches-publics.gouv.fr | GET + pagination (`startIndex`) | ✅ Actif |
| France Marchés | `francemarches` | francemarches.com | GET AJAX (XHR), filtres actifs | ✅ Actif |

### Détails des scrapers

#### OPCO Atlas
- Page liste + fiches détail
- Pas de recherche par mot-clé (liste statique des AOs)
- Pièces jointes : PDFs directs

#### OPCO Mobilités
- Site Typo3, pages statiques
- Archives désactivées par défaut (`include_archives=False`)
- 2 étapes : collecte liste → enrichissement fiche

#### e-Marchés Publics
- Recherche par mot-clé via POST avec token CSRF
- Pagination par offset
- Parsing HTML fiche détail avec regex corrigés pour dates françaises

#### achatpublic.com
- Architecture **deux passes** :
  1. Phase liste : collecte URLs des fiches (`ficheCsl.action?PCSLID=...`)
  2. Phase détail : visite chaque fiche, parse tous les champs
- Date limite parsée via classes CSS : `.sdmCardConsult__numberTime` + `.sdmCardConsult__ddyyyy`
- Pièces jointes : PDFs directs + tableau "Avis" (liens Consulter)

#### marches-publics.info
- Endpoint spécifique : `POST /Annonces/lister` (pas `/index.php`)
- Initialisation session requise : `GET /Annonces/lister` avant POST
- Extraction DCE intelligente : scoring par libellé exact → mots-clés → URL courte

#### PLACE (marches-publics.gouv.fr)
- 1880+ consultations en cours disponibles
- Recherche par mot-clé : `?AllCons&AllKeywords=formation`
- Pagination : `&startIndex=N&nb_resultats=20`
- Parsing basé sur blocs texte (structure HTML complexe)

#### France Marchés
- Filtres permanents actifs :
  - `types[]=171` — Services de formation
  - `secteurs-activite[]=9` — Services aux entreprises (droit, marketing, conseil, recrutement...)
- Nécessite init session (cookies) avant requêtes AJAX
- HTML fragmentaire retourné (pas JSON)

---

## Base de données

### Fichier
`appels_offres.duckdb` — généré automatiquement à la racine du projet.

### Schéma (identique pour toutes les tables)

| Colonne | Type | Description |
|---|---|---|
| `id` | TEXT (PK) | Hash SHA256 de l'URL (déduplication) |
| `sujet_ao` | TEXT | Catégorie / type de prestation |
| `titre` | TEXT | Intitulé de l'appel d'offres |
| `description` | TEXT | Objet / description |
| `date_publication` | DATE | Date de publication |
| `date_limite` | DATE | Date limite de remise des plis |
| `lien` | TEXT | URL de la fiche AO |
| `liens` | TEXT | JSON : liste des pièces jointes |
| `date_scraping` | TIMESTAMP | Horodatage de la dernière mise à jour |
| `source` | TEXT | Nom du scraper (ex: `opco_atlas`) |

### Structure des pièces jointes (`liens`)

```json
[
  {
    "titre": "Cahier des charges",
    "type_taille": "PDF 1.2 Mo",
    "url": "https://..."
  }
]
```

### Déduplication
Chaque AO est identifié par un **hash SHA256 de son URL**. Un AO déjà présent est mis à jour plutôt que dupliqué (`UPSERT`).

### Consultation manuelle

```python
import duckdb
con = duckdb.connect("appels_offres.duckdb")
# Tous les AOs
con.execute("SELECT source, COUNT(*) FROM opco_atlas GROUP BY source").fetchall()
# Supprimer les entrées corrompues
con.execute("DELETE FROM achatpublic WHERE description LIKE '%<div%'")
con.close()
```

---

## Dashboard

Le dashboard Streamlit (`app.py`) agrège toutes les tables de la base et offre :

### Fonctionnalités
- **Filtres sidebar** : source, sujet, mot-clé dans le titre
- **Badges urgence** : ⚠️ rouge si date limite < 7 jours
- **Barre de progression** : jours restants (sur 90 jours)
- **Pièces jointes** : liens cliquables directement dans la carte (max 5, le reste dans le détail)
- **Expander intégré** dans chaque carte : description complète + informations + toutes les PJ

### Structure d'une carte

```
┌─────────────────────────────────────────────────────┐
│ [Titre de l'AO]         [source] [sujet] [Xj rest.] │
│ 📅 Publié le —   ⏱ Limite : JJ/MM/AAAA             │
│ 📎 [Doc1.pdf]  [Doc2.pdf]  [Avis...]                │
│ ▼ Voir le détail                                     │
│   Description | Informations | Barre de progression  │
└─────────────────────────────────────────────────────┘
```

### Nettoyage HTML automatique
Le dashboard nettoie automatiquement les balises HTML résiduelles dans les descriptions au chargement (`BeautifulSoup.get_text()`).

---

## Configuration des mots-clés

Édite `keywords.json` pour personnaliser les termes de recherche utilisés par les scrapers qui acceptent une recherche textuelle (e-marchespublics, achatpublic, marches-publics.info, PLACE, France Marchés) :

```json
{
  "keywords": [
    "formation professionnelle",
    "ingénierie pédagogique",
    "organisme de formation",
    "conseil en formation",
    "bilan de compétences",
    "alternance",
    "apprentissage",
    "CPF",
    "OPCO"
  ]
}
```

Les scrapers à liste statique (OPCO Atlas, OPCO Mobilités, L'Opcommerce) ignorent ce fichier et récupèrent tous leurs AOs directement.

---

## Ajouter un nouveau scraper

### 1. Créer le fichier `scrapers/mon_scraper.py`

```python
from scrapers.base import BaseScraper
from keywords import KEYWORDS

class MonScraper(BaseScraper):

    TABLE_NAME = "mon_scraper"   # nom unique → nom de table DuckDB
    BASE_URL   = "https://..."

    def scrape(self) -> list[dict]:
        results = []
        # ... logique de scraping ...
        results.append({
            "sujet_ao"        : "Services",
            "titre"           : "Titre de l'AO",
            "description"     : "Description...",
            "date_publication": "5 janvier 2026",  # texte français
            "date_limite"     : "28 mars 2026",
            "lien"            : "https://...",      # clé de dédup
            "liens"           : [                   # pièces jointes
                {"titre": "DC1.pdf", "type_taille": "PDF", "url": "https://..."}
            ],
            "source"          : self.TABLE_NAME,
        })
        return results
```

### 2. L'enregistrer dans `scrapers/__init__.py`

```python
from scrapers.mon_scraper import MonScraper

ALL_SCRAPERS = [
    ...,
    MonScraper,
]
```

### 3. Tester

```bash
python run_scrapers.py mon_scraper
```

---

## Référence des fichiers

| Fichier | Rôle |
|---|---|
| `run_scrapers.py` | Lanceur CLI : tous les scrapers ou un seul |
| `app.py` | Dashboard Streamlit |
| `db.py` | Interface DuckDB : init tables, upsert, lecture, parse_date |
| `keywords.py` | Chargeur `keywords.json` → liste Python |
| `keywords.json` | Mots-clés configurables |
| `scrapers/base.py` | Classe abstraite avec HTTP helpers, validation, normalisation |
| `scrapers/__init__.py` | Registre `ALL_SCRAPERS` |
| `view_db.py` | Script CLI pour inspecter la base manuellement |
| `appels_offres.duckdb` | Base de données (ne pas committer — voir `.gitignore`) |

---

## .gitignore recommandé

```gitignore
*.duckdb
*.duckdb.wal
__pycache__/
*.pyc
.env
.ipynb_checkpoints/
```

---

## Commandes de référence rapide

```bash
python run_scrapers.py

python run_scrapers.py achatpublic

python run_scrapers.py --stats

streamlit run app.py

python view_db.py
```
