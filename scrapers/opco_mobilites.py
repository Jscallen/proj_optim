"""
scrapers/opco_mobilites.py — Scraper OPCO Mobilités
=====================================================
Source : https://www.opcomobilites.fr/qui-sommes-nous/marches-et-appels-doffres

Site HTML statique (Typo3) → requests + BeautifulSoup, pas de JS.
Pas de mots-clés : on parcourt toute la liste des AOs en cours + archives.

Structure observée :
  - Page liste  : /qui-sommes-nous/marches-et-appels-doffres
  - Page archives : /qui-sommes-nous/marches-et-appels-doffres/archives
  - Fiches détail : /qui-sommes-nous/marches-et-appels-doffres/appel-doffres/[slug]

Chaque carte sur la liste contient :
  - Tag "Consultation en cours"
  - Titre (h3)
  - Date de publication (format "21 mars 2023")
  - Liens PDF directement sur la carte (pièces jointes)
"""

import logging
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from scrapers.base import BaseScraper

logger = logging.getLogger(__name__)

BASE_URL  = "https://www.opcomobilites.fr"
LIST_URL  = f"{BASE_URL}/qui-sommes-nous/marches-et-appels-doffres"
ARCHIVE_URL = f"{LIST_URL}/archives"


class OpcoMobilitesScraper(BaseScraper):

    TABLE_NAME = "opco_mobilites"
    BASE_URL   = BASE_URL

    def __init__(self, include_archives: bool = False, **kwargs):
        super().__init__(**kwargs)
        self.include_archives = include_archives

    # ──────────────────────────────────────────────
    # Méthode principale
    # ──────────────────────────────────────────────

    def scrape(self) -> list[dict]:
        urls_to_scrape = [LIST_URL]
        if self.include_archives:
            urls_to_scrape.append(ARCHIVE_URL)

        # Collecte des liens de fiches depuis les pages liste
        all_fiche_urls: dict[str, dict] = {}  # url → métadonnées de la carte

        for list_url in urls_to_scrape:
            resp = self.get(list_url)
            if not resp:
                continue
            fiches = self._parse_list_page(resp.text)
            for fiche in fiches:
                if fiche["lien"] not in all_fiche_urls:
                    all_fiche_urls[fiche["lien"]] = fiche
            logger.info(f"[{self.TABLE_NAME}] {list_url} → {len(fiches)} AO(s)")
            self.pause()

        logger.info(f"[{self.TABLE_NAME}] {len(all_fiche_urls)} fiche(s) uniques à scraper")

        # Enrichissement avec les pages détail
        results = []
        for url, meta in all_fiche_urls.items():
            resp = self.get(url)
            if resp:
                ao = self._parse_detail_page(resp.text, url, meta)
                if ao:
                    results.append(ao)
            else:
                # Fallback : on garde les infos de la carte si la fiche est inaccessible
                results.append(meta)
            self.pause()

        return results

    # ──────────────────────────────────────────────
    # Parsing de la page liste
    # ──────────────────────────────────────────────

    def _parse_list_page(self, html: str) -> list[dict]:
        """
        Parse la page liste et retourne les métadonnées visibles sur les cartes.
        Structure : <a href="/...appel-doffres/slug">
                        <span>Consultation en cours</span>
                        <h3>Titre</h3>
                        <time>21 mars 2023</time>
                        (+ éventuels liens PDF)
                    </a>
        """
        soup = BeautifulSoup(html, "lxml")
        results = []
        seen = set()

        for a in soup.find_all("a", href=True):
            href = a["href"]
            if "/appel-doffres/" not in href:
                continue

            full_url = urljoin(BASE_URL, href)
            if full_url in seen:
                continue
            seen.add(full_url)

            # Titre : balise h3 dans le bloc
            h3 = a.find("h3")
            titre = h3.get_text(strip=True) if h3 else a.get_text(strip=True)

            if not titre:
                continue

            # Date de publication : balise time ou texte ressemblant à une date
            date_pub = ""
            time_el = a.find("time")
            if time_el:
                date_pub = time_el.get("datetime", "") or time_el.get_text(strip=True)
            else:
                # Cherche un pattern de date dans le texte du bloc
                text = a.get_text(" ", strip=True)
                m = re.search(
                    r"\d{1,2}\s+(?:janv?\.?|févr?\.?|mars|avr\.?|mai|juin|juil\.?|août|sept?\.?|oct\.?|nov\.?|déc\.?)\s+\d{4}",
                    text, re.I
                )
                if m:
                    date_pub = m.group(0)

            # Pièces jointes PDF directement sur la carte
            liens = []
            for pj_a in a.find_all("a", href=True):
                pj_href = pj_a["href"]
                if any(ext in pj_href.lower() for ext in [".pdf", ".doc", ".docx", ".zip"]):
                    pj_titre = pj_a.get_text(strip=True) or pj_href.split("/")[-1]
                    liens.append({
                        "titre"      : pj_titre,
                        "type_taille": self._guess_type(pj_href),
                        "url"        : urljoin(BASE_URL, pj_href),
                    })

            # Catégorie : tag visible ("Consultation en cours", etc.)
            tag_el = a.find("span")
            sujet_ao = tag_el.get_text(strip=True) if tag_el else "Consultation en cours"

            results.append({
                "sujet_ao"        : sujet_ao,
                "titre"           : titre,
                "description"     : "",
                "date_publication": date_pub,
                "date_limite"     : "",
                "lien"            : full_url,
                "liens"           : liens,
                "source"          : self.TABLE_NAME,
            })

        return results

    # ──────────────────────────────────────────────
    # Parsing de la fiche détail
    # ──────────────────────────────────────────────

    def _parse_detail_page(self, html: str, url: str, meta: dict) -> dict:
        """
        Enrichit les métadonnées avec le contenu de la fiche détail.
        Récupère : description complète, date limite, pièces jointes supplémentaires.
        """
        soup = BeautifulSoup(html, "lxml")
        text = soup.get_text(" ", strip=True)

        def _rx(pattern):
            m = re.search(pattern, text, re.S | re.I)
            return m.group(1).strip() if m else ""

        # ── Description ────────────────────────────
        # On cherche le bloc de contenu principal (article, .content, .main-content, etc.)
        description = ""
        for sel in ["article .content", "main .content", ".tx-opco-content", ".news-text",
                    "article", ".page-content", "main"]:
            el = soup.select_one(sel)
            if el:
                # Enlève nav, header, footer, breadcrumb
                for tag in el.find_all(["nav", "header", "footer", "aside"]):
                    tag.decompose()
                desc_text = el.get_text(separator="\n", strip=True)
                # Prend les 2000 premiers caractères utiles
                lines = [l.strip() for l in desc_text.splitlines() if len(l.strip()) > 30]
                description = "\n".join(lines[:10])
                if description:
                    break

        # ── Date limite ────────────────────────────
        DATE_RE = r"(\d{1,2}[/\.\-]\d{1,2}[/\.\-]\d{2,4})"
        MOIS_RE = r"(\d{1,2}\s+(?:janv?\.?|févr?\.?|mars|avr\.?|mai|juin|juil\.?|août|sept?\.?|oct\.?|nov\.?|déc\.?)\s+\d{4})"

        date_limite = (
            _rx(rf"[Dd]ate limite[^:]*:\s*{DATE_RE}")
            or _rx(rf"[Dd]ate limite[^:]*:\s*{MOIS_RE}")
            or _rx(rf"[Rr]emise des offres?[^:]*:\s*{DATE_RE}")
            or _rx(rf"[Dd][ée]p[ôo]t[^:]*:\s*{DATE_RE}")
            or _rx(rf"[Cc]l[ôo]ture[^:]*:\s*{DATE_RE}")
        )

        # ── Pièces jointes ─────────────────────────
        # Fusion des PJ de la carte + celles trouvées dans la fiche
        liens = list(meta.get("liens", []))
        seen_urls = {pj["url"] for pj in liens}

        for a in soup.find_all("a", href=True):
            href = a["href"]
            full = urljoin(BASE_URL, href)
            if full in seen_urls:
                continue
            if any(ext in href.lower() for ext in [".pdf", ".doc", ".docx", ".zip", ".xls", ".xlsx"]):
                pj_titre = a.get_text(strip=True) or href.split("/")[-1]
                liens.append({
                    "titre"      : pj_titre,
                    "type_taille": self._guess_type(href),
                    "url"        : full,
                })
                seen_urls.add(full)

        return {
            "sujet_ao"        : meta.get("sujet_ao", ""),
            "titre"           : meta.get("titre", ""),
            "description"     : description or meta.get("description", ""),
            "date_publication": meta.get("date_publication", ""),
            "date_limite"     : date_limite or meta.get("date_limite", ""),
            "lien"            : url,
            "liens"           : liens,
            "source"          : self.TABLE_NAME,
        }

    # ──────────────────────────────────────────────
    # Helpers
    # ──────────────────────────────────────────────

    @staticmethod
    def _guess_type(href: str) -> str:
        href_low = href.lower()
        for ext in [".pdf", ".docx", ".doc", ".xlsx", ".xls", ".zip"]:
            if ext in href_low:
                return ext.lstrip(".").upper()
        return ""
