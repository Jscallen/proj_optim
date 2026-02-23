"""
scrapers/base.py — Classe abstraite commune à tous les scrapers
================================================================
Chaque nouveau scraper hérite de BaseScraper et implémente :
  - TABLE_NAME  : nom de la table DuckDB (ex: "opco_atlas")
  - scrape()    : retourne une liste de dicts au format commun

Format commun retourné par scrape() :
    {
        "sujet_ao"        : str,   # catégorie / type
        "titre"           : str,
        "description"     : str,
        "date_publication": str,   # texte brut, ex: "5 janvier 2026"
        "date_limite"     : str,   # texte brut, ex: "2 mars 2026"
        "lien"            : str,   # URL de la fiche AO (clé de dédup)
        "liens"           : list,  # [{"titre": ..., "type_taille": ..., "url": ...}]
        "source"          : str,   # == TABLE_NAME
    }
"""

import logging
import time
from abc import ABC, abstractmethod

import requests

logger = logging.getLogger(__name__)

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "fr-FR,fr;q=0.9",
}


class BaseScraper(ABC):
    """Classe de base pour tous les scrapers d'appels d'offres."""

    # À définir dans chaque scraper enfant
    TABLE_NAME: str = ""
    BASE_URL: str   = ""

    def __init__(
        self,
        delay: float = 1.5,
        max_pages: int = 20,
        fetch_details: bool = True,
        headers: dict | None = None,
    ):
        self.delay        = delay
        self.max_pages    = max_pages
        self.fetch_details = fetch_details
        self.session      = requests.Session()
        self.session.headers.update(headers or DEFAULT_HEADERS)

    # ──────────────────────────────────────────────
    # Méthode principale (à implémenter)
    # ──────────────────────────────────────────────

    @abstractmethod
    def scrape(self) -> list[dict]:
        """
        Lance le scraping complet et retourne une liste de dicts
        au format commun (voir module docstring).
        """
        ...

    # ──────────────────────────────────────────────
    # Helpers HTTP
    # ──────────────────────────────────────────────

    def get(self, url: str, **kwargs) -> requests.Response | None:
        """GET avec gestion d'erreur et retry simple."""
        for attempt in range(3):
            try:
                resp = self.session.get(url, timeout=15, **kwargs)
                resp.raise_for_status()
                return resp
            except requests.RequestException as e:
                logger.warning(f"[{self.TABLE_NAME}] Tentative {attempt + 1}/3 échouée : {url} — {e}")
                if attempt < 2:
                    time.sleep(self.delay * 2)
        logger.error(f"[{self.TABLE_NAME}] Abandon après 3 tentatives : {url}")
        return None

    def pause(self) -> None:
        """Pause de politesse entre les requêtes."""
        time.sleep(self.delay)

    # ──────────────────────────────────────────────
    # Validation du format de sortie
    # ──────────────────────────────────────────────

    def _validate(self, ao: dict) -> bool:
        """
        Vérifie qu'un AO contient au minimum un titre et un lien.
        Logge un avertissement et retourne False si ce n'est pas le cas.
        """
        if not ao.get("titre") or not ao.get("lien"):
            logger.warning(f"[{self.TABLE_NAME}] AO ignoré (titre ou lien manquant) : {ao}")
            return False
        return True

    def _normalize(self, ao: dict) -> dict:
        """
        Assure que tous les champs du schéma commun sont présents,
        avec des valeurs par défaut si nécessaire.
        """
        return {
            "sujet_ao"        : ao.get("sujet_ao", ""),
            "titre"           : ao.get("titre", "").strip(),
            "description"     : ao.get("description", "").strip(),
            "date_publication": ao.get("date_publication", ""),
            "date_limite"     : ao.get("date_limite", ""),
            "lien"            : ao.get("lien", "").strip(),
            "liens"           : ao.get("liens", []),
            "source"          : self.TABLE_NAME,
        }

    def run(self) -> list[dict]:
        """
        Point d'entrée public :
        Lance scrape(), valide et normalise chaque AO.
        """
        logger.info(f"[{self.TABLE_NAME}] Démarrage du scraping...")
        raw_results = self.scrape()

        results = []
        for ao in raw_results:
            normalized = self._normalize(ao)
            if self._validate(normalized):
                results.append(normalized)

        logger.info(f"[{self.TABLE_NAME}] {len(results)} AO(s) valides récupérés.")
        return results
