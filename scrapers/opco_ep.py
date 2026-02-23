"""
scrapers/opco_ep.py — Scraper OPCO EP
======================================
Source réelle : https://www.opcoep.fr/appels-d-offres

La page /marches-publics est vide — elle renvoie vers marches-publics.info
qui ne contient aucun AO en cours. Les vrais AOs sont listés sur :
  https://www.opcoep.fr/appels-d-offres?page=N

Structure (Drupal CMS) :
  - Page liste paginée : /appels-d-offres?page=0,1,2...
  - Fiches détail      : /appels-d-offres/[slug]

Pas de mots-clés nécessaires : on parcourt toute la liste.
"""

import logging
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from scrapers.base import BaseScraper

logger = logging.getLogger(__name__)

BASE_URL = "https://www.opcoep.fr"
LIST_URL = f"{BASE_URL}/appels-d-offres"


class OpcoEpScraper(BaseScraper):

    TABLE_NAME = "opco_ep"
    BASE_URL   = BASE_URL

    # ──────────────────────────────────────────────
    # Méthode principale
    # ──────────────────────────────────────────────

    def scrape(self) -> list[dict]:
        fiche_urls: dict[str, bool] = {}  # url → True

        # ── Collecte des liens de fiches via la pagination ──
        page = 0
        while True:
            url = f"{LIST_URL}?page={page}" if page > 0 else LIST_URL
            resp = self.get(url)
            if not resp:
                break

            soup  = BeautifulSoup(resp.text, "lxml")
            links = self._extract_fiche_links(soup)

            if not links:
                break

            new = 0
            for lnk in links:
                if lnk not in fiche_urls:
                    fiche_urls[lnk] = True
                    new += 1

            logger.info(f"[{self.TABLE_NAME}] page {page} → {len(links)} fiches (+{new} nouvelles)")

            # Arrêt si aucune nouvelle fiche (doublons = fin de pagination)
            if new == 0:
                break

            # Vérifie qu'il existe bien une page suivante
            if not self._has_next_page(soup, page):
                break

            page += 1
            self.pause()

        logger.info(f"[{self.TABLE_NAME}] {len(fiche_urls)} fiche(s) uniques à scraper")

        # ── Parsing de chaque fiche détail ──────────────
        results = []
        for url in fiche_urls:
            resp = self.get(url)
            if not resp:
                continue
            ao = self._parse_fiche(resp.text, url)
            if ao:
                results.append(ao)
            self.pause()

        return results

    # ──────────────────────────────────────────────
    # Extraction des liens de fiches depuis la liste
    # ──────────────────────────────────────────────

    def _extract_fiche_links(self, soup: BeautifulSoup) -> list[str]:
        """
        Cherche les liens vers les fiches AO.
        Pattern attendu : /appels-d-offres/[slug] (pas juste /appels-d-offres)
        """
        links = []
        seen  = set()
        for a in soup.find_all("a", href=True):
            href = a["href"]
            full = urljoin(BASE_URL, href)
            # Filtre : sous-page de /appels-d-offres/ avec un slug
            if (
                re.search(r"/appels-d-offres/[a-z0-9\-]+", href)
                and "?" not in href
                and full not in seen
            ):
                seen.add(full)
                links.append(full)
        return links

    def _has_next_page(self, soup: BeautifulSoup, current_page: int) -> bool:
        """Vérifie la présence d'un lien page suivante dans la pagination Drupal."""
        # Drupal : li.pager__item--next ou a[rel="next"] ou ?page=N+1
        next_el = (
            soup.select_one("li.pager__item--next a")
            or soup.find("a", {"rel": "next"})
            or soup.find("a", href=re.compile(rf"[?&]page={current_page + 1}"))
        )
        return next_el is not None

    # ──────────────────────────────────────────────
    # Parsing d'une fiche détail
    # ──────────────────────────────────────────────

    def _parse_fiche(self, html: str, url: str) -> dict | None:
        soup = BeautifulSoup(html, "lxml")
        text = soup.get_text(separator="\n", strip=True)

        def _t(*selectors):
            for sel in selectors:
                el = soup.select_one(sel)
                if el:
                    return el.get_text(" ", strip=True)
            return ""

        def _rx(pattern):
            m = re.search(pattern, text, re.S | re.I)
            return m.group(1).strip() if m else ""

        # ── Titre ──────────────────────────────────
        titre = (
            _t("h1.page-title", "h1.node__title", "h1", ".field--name-title")
        )
        if not titre:
            return None

        # ── Description ────────────────────────────
        description = ""
        for sel in [
            ".field--name-body",
            ".field--name-field-description",
            ".node__content p",
            "article p",
        ]:
            el = soup.select_one(sel)
            if el:
                lines = [l.strip() for l in el.get_text("\n").splitlines() if len(l.strip()) > 20]
                description = " ".join(lines[:8])
                if description:
                    break

        # ── Dates ──────────────────────────────────
        DATE_RE  = r"(\d{1,2}[/\.\-]\d{1,2}[/\.\-]\d{2,4})"
        MOIS_RE  = r"(\d{1,2}\s+(?:janvier|février|mars|avril|mai|juin|juillet|août|septembre|octobre|novembre|décembre)\s+\d{4})"
        DATE_ANY = rf"(?:{DATE_RE}|{MOIS_RE})"

        date_pub = (
            _t(".field--name-field-date-publication", ".field--name-created", "time.datetime")
            or _rx(rf"[Pp]ubli[ée]{{1,2}}\s*(?:le)?\s*:?\s*{DATE_ANY}")
        )

        date_limite = (
            _t(".field--name-field-date-limite", ".field--name-field-date-cloture")
            or _rx(rf"[Dd]ate limite[^:]*:\s*{DATE_ANY}")
            or _rx(rf"[Dd]ate de cl[ôo]ture[^:]*:\s*{DATE_ANY}")
            or _rx(rf"[Rr]emise des offres?[^:]*:\s*{DATE_ANY}")
            or _rx(rf"[Dd][ée]p[ôo]t[^:]*:\s*{DATE_ANY}")
        )

        # ── Sujet AO ───────────────────────────────
        sujet_ao = (
            _t(".field--name-field-type-prestation", ".field--name-field-categorie",
               ".field--name-field-nature", "[class*='type']")
            or _rx(r"(?:Type|Nature|Catégorie)\s*(?:de prestation|de marché)?\s*:\s*(.+?)(?:\n|$)")
            or "Formation / Accompagnement"
        )

        # ── Pièces jointes ─────────────────────────
        liens = []
        seen_urls = set()
        for a in soup.find_all("a", href=True):
            href = a["href"]
            full = urljoin(BASE_URL, href)
            if full in seen_urls:
                continue
            if any(ext in href.lower() for ext in [".pdf", ".doc", ".docx", ".zip", ".xls", ".xlsx"]):
                pj_titre = a.get_text(strip=True) or href.split("/")[-1]
                ext = next((e.lstrip(".").upper() for e in [".pdf",".docx",".doc",".xlsx",".zip"] if e in href.lower()), "")
                liens.append({"titre": pj_titre, "type_taille": ext, "url": full})
                seen_urls.add(full)

        # Nettoie le titre (souvent dupliqué)
        titre_clean = re.sub(r"\s+", " ", titre).strip()[:250]

        return {
            "sujet_ao"        : sujet_ao.strip()[:100],
            "titre"           : titre_clean,
            "description"     : description[:2000],
            "date_publication": date_pub.strip() if date_pub else "",
            "date_limite"     : date_limite.strip() if date_limite else "",
            "lien"            : url,
            "liens"           : liens,
            "source"          : self.TABLE_NAME,
        }
