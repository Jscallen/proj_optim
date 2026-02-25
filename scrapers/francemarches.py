"""
scrapers/francemarches.py — Scraper francemarches.com
======================================================
Source : https://www.francemarches.com/recherche?q=&types%5B%5D=171&etat=en-cours

Comportement observé :
  - Requête GET avec header X-Requested-With: XMLHttpRequest
  - Retourne du HTML fragmentaire (liste de <a class="offerResult">)
  - Nécessite d'abord une visite de la page pour obtenir les cookies de session
  - Pagination via &page=N

Structure HTML d'une carte :
  <a href="/appel-offre/[slug]" class="offerResult">
    <div class="offerResult__header-num">001</div>
    <div class="offerResult__header-client">REGION GUADELOUPE</div>
    ...dates, description...
  </a>

types[]=171 = Services de formation
"""

import logging
import re
from urllib.parse import urljoin, urlencode

from bs4 import BeautifulSoup

from keywords import KEYWORDS
from scrapers.base import BaseScraper

logger = logging.getLogger(__name__)

BASE_URL   = "https://www.francemarches.com"
SEARCH_URL = f"{BASE_URL}/recherche"

HEADERS = {
    "User-Agent"      : "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0 Safari/537.36",
    "Accept"          : "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
    "Accept-Language" : "fr-FR,fr;q=0.9",
    "Referer"         : SEARCH_URL,
    "X-Requested-With": "XMLHttpRequest",
}


class FranceMarchesScraper(BaseScraper):

    TABLE_NAME = "francemarches"
    BASE_URL   = BASE_URL

    def __init__(self, keywords: list[str] | None = None, **kwargs):
        super().__init__(**kwargs)
        self.keywords = keywords if keywords is not None else KEYWORDS
        # Init session avec cookies
        self.session.headers.update(HEADERS)
        self._init_session()

    def _init_session(self):
        """Visite la page d'accueil pour obtenir les cookies de session."""
        try:
            self.session.get(BASE_URL, timeout=15)
            self.session.get(SEARCH_URL, timeout=15)
        except Exception as e:
            logger.warning(f"[{self.TABLE_NAME}] Init session : {e}")

    # ──────────────────────────────────────────────
    # Méthode principale
    # ──────────────────────────────────────────────

    def scrape(self) -> list[dict]:
        all_results: dict[str, dict] = {}

        for keyword in self.keywords:
            logger.info(f"[{self.TABLE_NAME}] Recherche « {keyword} »")
            results = self._search_keyword(keyword)
            new = 0
            for ao in results:
                uid = ao.get("_slug") or ao.get("lien")
                if uid and uid not in all_results:
                    all_results[uid] = ao
                    new += 1
            if new:
                logger.info(f"[{self.TABLE_NAME}]   → +{new} (total={len(all_results)})")
            self.pause()

        output = []
        for ao in all_results.values():
            ao.pop("_slug", None)
            output.append(ao)

        return output

    # ──────────────────────────────────────────────
    # Recherche par mot-clé + pagination
    # ──────────────────────────────────────────────

    def _search_keyword(self, keyword: str) -> list[dict]:
        results   = []
        seen_slugs = set()
        page       = 1

        while True:
            params = {
                "q"                    : keyword,
                "types[]"              : "171",   # Services de formation
                "secteurs-activite[]"  : "9",     # Services aux entreprises
                "etat"                 : "en-cours",
                "page"                 : page,
            }
            url  = f"{SEARCH_URL}?{urlencode(params)}"
            resp = self.get(url)
            if not resp:
                break

            items = self._parse_cards(resp.text, keyword)
            if not items:
                break

            added = 0
            for ao in items:
                slug = ao.get("_slug") or ao.get("lien")
                if slug not in seen_slugs:
                    seen_slugs.add(slug)
                    results.append(ao)
                    added += 1

            if not added:
                break

            # Vérifie s'il y a une page suivante
            soup = BeautifulSoup(resp.text, "lxml")
            if not self._has_next_page(soup, page):
                break

            page += 1
            self.pause()

        return results

    # ──────────────────────────────────────────────
    # Parsing des cartes de la liste
    # ──────────────────────────────────────────────

    def _parse_cards(self, html: str, keyword: str = "") -> list[dict]:
        soup    = BeautifulSoup(html, "lxml")
        results = []

        # Chaque AO est un <a class="offerResult ...">
        cards = soup.select("a.offerResult")
        logger.debug(f"[{self.TABLE_NAME}] {len(cards)} cartes trouvées")

        for card in cards:
            ao = self._parse_card(card, keyword)
            if ao:
                results.append(ao)

        return results

    def _parse_card(self, card, keyword: str = "") -> dict | None:
        # ── Lien + slug ────────────────────────────
        href = card.get("href", "")
        if not href:
            return None
        lien = urljoin(BASE_URL, href)
        # Slug = identifiant unique (ex: "10gu18164-2026-marche-service-formation")
        slug = href.split("?")[0].strip("/").split("/")[-1]

        text = card.get_text(separator="\n", strip=True)

        def _sel(selector: str) -> str:
            el = card.select_one(selector)
            return el.get_text(strip=True) if el else ""

        def _rx(pattern, flags=re.S | re.I):
            m = re.search(pattern, text, flags)
            return m.group(1).strip() if m else ""

        # ── Organisme ──────────────────────────────
        organisme = (
            _sel(".offerResult__header-client")
            or _sel(".offerResult__client")
            or _sel("[class*='client']")
        )

        # ── Numéro / référence ──────────────────────
        num = _sel(".offerResult__header-num") or _sel("[class*='num']")

        # ── Titre ──────────────────────────────────
        titre = (
            _sel(".offerResult__title")
            or _sel(".offerResult__name")
            or _sel("h2")
            or _sel("h3")
            or _sel("[class*='title']")
            or _sel("[class*='name']")
        )
        # Fallback : reconstruit depuis le slug
        if not titre:
            titre = slug.replace("-", " ").title()

        # ── Description ────────────────────────────
        description = (
            _sel(".offerResult__description")
            or _sel(".offerResult__body")
            or _sel("[class*='description']")
            or _sel("[class*='body']")
        )

        # ── Date limite ────────────────────────────
        MOIS_LONG = r"(?:janvier|février|mars|avril|mai|juin|juillet|août|septembre|octobre|novembre|décembre)"
        MOIS_ABBR = r"(?:jan\.?|fév\.?|mars|avr\.?|mai|juin|juil\.?|ao[uû]t|sep\.?|oct\.?|nov\.?|déc\.?)"
        DATE_RE   = rf"\d{{1,2}}\s+(?:{MOIS_LONG}|{MOIS_ABBR})\s+\d{{4}}"

        date_limite = (
            _sel(".offerResult__date-cloture")
            or _sel(".offerResult__deadline")
            or _sel("[class*='cloture']")
            or _sel("[class*='deadline']")
            or _sel("[class*='date-fin']")
        )
        if not date_limite:
            # Cherche dans le texte : "Clôture : 15 mars 2026" ou "Date limite : ..."
            date_limite = (
                _rx(rf"[Cc]l[ôo]ture\s*:\s*({DATE_RE})")
                or _rx(rf"[Ll]imite\s*:\s*({DATE_RE})")
                or _rx(rf"[Dd][ée]p[ôo]t\s*:\s*({DATE_RE})")
                or _rx(rf"({DATE_RE})")  # fallback : première date trouvée
            )

        # ── Date publication ────────────────────────
        date_pub = (
            _sel(".offerResult__date-publication")
            or _sel("[class*='publication']")
            or _rx(rf"[Pp]ubli[ée]{{1,2}}\s*(?:le)?\s*:?\s*({DATE_RE})")
        )

        # ── Sujet / catégorie ───────────────────────
        sujet_ao = (
            _sel(".offerResult__type")
            or _sel(".offerResult__category")
            or _sel("[class*='type']")
            or "Formation / Services"
        )

        # ── Source logo / journal ───────────────────
        source_label = ""
        img = card.select_one(".offerResult__header-logo img")
        if img:
            source_label = img.get("alt", "") or img.get("title", "")

        # Description enrichie si vide
        if not description and (organisme or source_label):
            desc_parts = [p for p in [organisme, source_label] if p]
            description = " — ".join(desc_parts)

        if not titre:
            return None

        return {
            "_slug"           : slug,
            "sujet_ao"        : sujet_ao[:100],
            "titre"           : titre[:250],
            "description"     : description[:2000],
            "date_publication": date_pub.strip() if date_pub else "",
            "date_limite"     : date_limite.strip() if date_limite else "",
            "lien"            : lien,
            "liens"           : [],
            "source"          : self.TABLE_NAME,
        }

    # ──────────────────────────────────────────────
    # Pagination
    # ──────────────────────────────────────────────

    def _has_next_page(self, soup: BeautifulSoup, current_page: int) -> bool:
        # Cherche lien page suivante
        next_el = (
            soup.find("a", string=re.compile(r"suivant|next|>", re.I))
            or soup.find("a", {"rel": "next"})
            or soup.find("a", href=re.compile(rf"page={current_page + 1}"))
            or soup.select_one(".pagination .next")
            or soup.select_one("[class*='pagination'] [class*='next']")
        )
        return next_el is not None