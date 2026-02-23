"""
scrapers/opco_atlas.py — Scraper OPCO Atlas
============================================
Source : https://www.opco-atlas.fr/appels-offres.html

Typologies disponibles :
  - "3829" → Prestation Atlas
  - "266"  → Prestation d'études
  - None   → toutes

Périodes disponibles :
  - "in-progress" → AOs en cours
  - "finish"      → AOs terminés
  - None          → toutes
"""

import logging
from urllib.parse import urljoin, urlencode

from bs4 import BeautifulSoup

from scrapers.base import BaseScraper

logger = logging.getLogger(__name__)

BASE_URL  = "https://www.opco-atlas.fr"
LIST_PATH = "/appels-offres.html"


class OpcoAtlasScraper(BaseScraper):

    TABLE_NAME = "opco_atlas"
    BASE_URL   = BASE_URL

    def __init__(
        self,
        periode: str | None = "in-progress",
        typologie: str | None = None,   # None = toutes les typologies
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.periode   = periode
        self.typologie = typologie

    # ──────────────────────────────────────────────
    # Méthode principale
    # ──────────────────────────────────────────────

    def scrape(self) -> list[dict]:
        """Scrape toutes les pages de liste puis les pages détail."""
        all_aos = []

        for page in range(self.max_pages):
            url = self._build_list_url(page)
            resp = self.get(url)
            if not resp:
                break

            aos, has_next = self._parse_list_page(resp.text)
            all_aos.extend(aos)
            logger.info(f"[opco_atlas] Page {page + 1} : {len(aos)} AO(s) (total={len(all_aos)})")

            if not aos or not has_next:
                break
            self.pause()

        if self.fetch_details and all_aos:
            logger.info(f"[opco_atlas] Récupération des détails ({len(all_aos)} AO(s))...")
            all_aos = [self._enrich_with_detail(ao) for ao in all_aos]

        return all_aos

    # ──────────────────────────────────────────────
    # Construction des URLs
    # ──────────────────────────────────────────────

    def _build_list_url(self, page: int = 0) -> str:
        params = {}

        filters = []
        if self.typologie:
            filters.append(f"typologie:{self.typologie}")
        for i, f in enumerate(filters):
            params[f"f[{i}]"] = f

        if self.periode:
            params["period"] = self.periode

        if page > 0:
            params["page"] = page

        return f"{BASE_URL}{LIST_PATH}?{urlencode(params)}"

    # ──────────────────────────────────────────────
    # Parsing — page de liste
    # ──────────────────────────────────────────────

    def _parse_list_page(self, html: str) -> tuple[list[dict], bool]:
        """
        Parse une page de liste et retourne (liste_aos, has_next_page).
        """
        soup = BeautifulSoup(html, "html.parser")
        results = []
        seen_urls = set()

        MOIS = (
            "janvier", "février", "mars", "avril", "mai", "juin",
            "juillet", "août", "septembre", "octobre", "novembre", "décembre",
        )

        for link in soup.find_all("a", href=True):
            href = link["href"]
            if "/appels-d-offres/" not in href:
                continue

            full_url = urljoin(BASE_URL, href)
            if full_url in seen_urls:
                continue

            text = link.get_text(separator="\n", strip=True)
            if not text:
                continue

            lines = [l.strip() for l in text.splitlines() if l.strip()]
            date_lines  = [l for l in lines if any(m in l.lower() for m in MOIS)]
            other_lines = [l for l in lines if l not in date_lines]

            results.append({
                "lien"  : full_url,
                "titre" : other_lines[0] if other_lines else "",
            })
            seen_urls.add(full_url)

        # Détection page suivante
        has_next = bool(
            soup.find("a", string=lambda t: t and "suivant" in t.lower()) or
            soup.find("a", rel="next") or
            soup.find("li", class_="pager__item--next")
        )

        return results, has_next

    # ──────────────────────────────────────────────
    # Parsing — page détail
    # ──────────────────────────────────────────────

    def _enrich_with_detail(self, ao: dict) -> dict:
        """Récupère et fusionne les données de la page détail dans l'AO."""
        resp = self.get(ao["lien"])
        if not resp:
            return ao

        detail = self._parse_detail_page(resp.text, ao["lien"])
        ao.update(detail)
        self.pause()
        return ao

    def _parse_detail_page(self, html: str, url: str) -> dict:
        """
        Parse une fiche AO et retourne un dict au format commun.

        Sélecteurs CSS (structure Drupal réelle du site) :
          Titre            → h1.title
          Dates début/fin  → .field--name-field-date-debut-fin time
          Date publication → .wrapper-date-publication .content-information
          Date limite      → .wrapper-date-limite-publication .content-information
          Catégorie        → .wrapper-categorie .content-information
          Résumé           → .field--name-field-description-resume
          Description      → .wrapper-description
          Pièces jointes   → .document-appel-offre a (.title + .type-size + href)
        """
        soup = BeautifulSoup(html, "html.parser")
        data = {}

        # ── Titre ──────────────────────────────────
        h1 = soup.find("h1", class_="title")
        data["titre"] = h1.get_text(strip=True) if h1 else ""

        # ── Informations structurées ─────────────────────
        wrapper_info = soup.find("div", class_="wrapper-information-ao")

        def get_info(cls: str) -> str:
            if not wrapper_info:
                return ""
            div = wrapper_info.find("div", class_=cls)
            if div:
                content = div.find("div", class_="content-information")
                return content.get_text(strip=True) if content else ""
            return ""

        data["sujet_ao"]          = get_info("wrapper-categorie")
        data["date_publication"]  = get_info("wrapper-date-publication")
        data["date_limite"]       = get_info("wrapper-date-limite-publication")

        # ── Description ────────────────────────────
        # On concatène le résumé (chapô) + la description complète
        resume_div = soup.find("div", class_="field--name-field-description-resume")
        resume = resume_div.get_text(strip=True) if resume_div else ""

        desc_div = soup.find("div", class_="wrapper-description")
        description = desc_div.get_text(separator="\n", strip=True) if desc_div else ""

        data["description"] = "\n\n".join(filter(None, [resume, description]))

        # ── Pièces jointes ─────────────────────────
        liens = []
        for doc_div in soup.find_all("div", class_="document-appel-offre"):
            a_tag = doc_div.find("a", href=True)
            if not a_tag:
                continue
            titre_span    = a_tag.find("span", class_="title")
            typesize_span = a_tag.find("span", class_="type-size")
            liens.append({
                "titre"      : titre_span.get_text(strip=True)    if titre_span    else "",
                "type_taille": typesize_span.get_text(strip=True)  if typesize_span else "",
                "url"        : a_tag["href"],
            })
        data["liens"] = liens

        return data
