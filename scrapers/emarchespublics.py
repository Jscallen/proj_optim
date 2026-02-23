"""
scrapers/emarchespublics.py — Scraper e-marchespublics.com
===========================================================
Source : https://www.e-marchespublics.com/appel-offre

Site HTML classique (Laravel) → requests + BeautifulSoup, pas de JS.
Deux modes de collecte :
  1. POST /appel-offre avec mot-clé (what=...)
  2. GET  /appel-offre/activite/tous/formation-edition (catégorie)

Adapté depuis le script original pour s'intégrer dans le projet :
  - Hérite de BaseScraper
  - Utilise keywords.py
  - Retourne le format commun (pas de CSV)
  - Déduplication via DuckDB (url comme clé)
"""

import random
import re
import time
from urllib.parse import urljoin, urlencode

from bs4 import BeautifulSoup

from keywords import KEYWORDS
from scrapers.base import BaseScraper

BASE_URL = "https://www.e-marchespublics.com"
POST_URL = f"{BASE_URL}/appel-offre"

# Catégories à parcourir en plus des mots-clés
ACTIVITY_URLS = [
    f"{BASE_URL}/appel-offre/activite/tous/formation-edition",
]

THROTTLE = (0.6, 1.2)

# Pattern URL d'une fiche AO
AO_PATTERN = re.compile(r"/appel-offre/[a-z][^#\s\"']+/\d+/\d+$")


class EmarchespublicsScraper(BaseScraper):

    TABLE_NAME = "emarchespublics"
    BASE_URL   = BASE_URL

    def __init__(self, keywords: list[str] | None = None, **kwargs):
        super().__init__(**kwargs)
        self.keywords = keywords if keywords is not None else KEYWORDS
        self._token   = ""

    # ──────────────────────────────────────────────
    # Méthode principale
    # ──────────────────────────────────────────────

    def scrape(self) -> list[dict]:
        # Initialise la session et récupère le token CSRF
        self._init_session()

        # Phase 1 : collecte de toutes les URLs de fiches
        all_urls = set()

        for keyword in self.keywords:
            urls = self._search_keyword(keyword)
            before = len(all_urls)
            all_urls.update(urls)
            if len(all_urls) > before:
                self._log(f"« {keyword} » → +{len(all_urls)-before} (total={len(all_urls)})")

        for act_url in ACTIVITY_URLS:
            urls = self._scrape_activity(act_url)
            before = len(all_urls)
            all_urls.update(urls)
            if len(all_urls) > before:
                self._log(f"Activité → +{len(all_urls)-before} (total={len(all_urls)})")

        self._log(f"{len(all_urls)} URLs uniques à scraper")

        # Phase 2 : parse de chaque fiche
        results = []
        for url in sorted(all_urls):
            ao = self._parse_fiche(url)
            if ao:
                results.append(ao)

        return results

    # ──────────────────────────────────────────────
    # Initialisation session + CSRF
    # ──────────────────────────────────────────────

    def _init_session(self) -> None:
        resp = self.get(BASE_URL)
        if not resp:
            raise RuntimeError("Impossible de joindre e-marchespublics.com")
        soup = BeautifulSoup(resp.text, "lxml")
        token_el = soup.find("input", {"name": "_token"})
        self._token = token_el["value"] if token_el else ""
        self._log(f"Session OK — token={self._token[:20]}…")

    # ──────────────────────────────────────────────
    # Collecte via POST (mot-clé)
    # ──────────────────────────────────────────────

    def _search_keyword(self, keyword: str) -> list[str]:
        all_links = []
        seen = set()

        # Page 1 : POST
        payload = {
            "_token"     : self._token,
            "category"   : "Tous",
            "notice_type": "AAPC",
            "what"       : keyword,
            "where"      : "all",
        }
        try:
            resp = self.session.post(POST_URL, data=payload, timeout=30)
            resp.raise_for_status()
        except Exception as e:
            self._log(f"POST « {keyword} » échoué : {e}")
            return []

        soup = BeautifulSoup(resp.text, "lxml")
        links = self._extract_fiche_links(soup)
        all_links.extend(links)
        seen.update(links)

        # Pagination
        total = 0
        nb_el = soup.select_one(".result-number")
        if nb_el:
            try:
                total = int(re.sub(r"\D", "", nb_el.get_text()))
            except ValueError:
                pass

        page_size = max(len(links), 20) if links else 20
        if total > page_size:
            offset = page_size
            page   = 2
            while offset < total:
                self.pause()
                url_page = f"{POST_URL}?{urlencode({'what': keyword, 'offset': offset})}"
                resp_p = self.get(url_page)
                if not resp_p:
                    break
                soup_p = BeautifulSoup(resp_p.text, "lxml")
                new = [l for l in self._extract_fiche_links(soup_p) if l not in seen]
                if not new:
                    # Essai avec page=N
                    url_page2 = f"{POST_URL}?{urlencode({'what': keyword, 'page': page})}"
                    resp_p2 = self.get(url_page2)
                    if resp_p2:
                        soup_p2 = BeautifulSoup(resp_p2.text, "lxml")
                        new = [l for l in self._extract_fiche_links(soup_p2) if l not in seen]
                if not new:
                    break
                all_links.extend(new)
                seen.update(new)
                offset += page_size
                page   += 1

        self.pause()
        return all_links

    # ──────────────────────────────────────────────
    # Collecte via URL d'activité
    # ──────────────────────────────────────────────

    def _scrape_activity(self, url: str) -> list[str]:
        all_links = []
        seen = set()
        page = 1

        while True:
            page_url = url if page == 1 else f"{url}?page={page}"
            resp = self.get(page_url)
            if not resp:
                break

            soup  = BeautifulSoup(resp.text, "lxml")
            links = [l for l in self._extract_fiche_links(soup) if l not in seen]
            all_links.extend(links)
            seen.update(links)

            if not links:
                break

            next_link = (
                soup.find("a", string=re.compile(r"Suivant|›|>>", re.I))
                or soup.find("a", {"rel": "next"})
                or soup.select_one("li.next a, .pagination a.next")
            )
            page_links = soup.find_all("a", href=re.compile(rf"\?page={page+1}"))
            if not next_link and not page_links:
                break

            page += 1
            self.pause()

        return all_links

    # ──────────────────────────────────────────────
    # Parsing d'une fiche → format commun
    # ──────────────────────────────────────────────

    def _parse_fiche(self, url: str) -> dict | None:
        resp = self.get(url)
        if not resp:
            return None

        soup = BeautifulSoup(resp.text, "lxml")
        text = soup.get_text(" ", strip=True)

        def _t(*selectors):
            for sel in selectors:
                el = soup.select_one(sel)
                if el:
                    return el.get_text(" ", strip=True)
            return ""

        def _rx(pattern):
            m = re.search(pattern, text, re.S | re.I)
            return m.group(1).strip() if m else ""

        # Infos depuis l'URL
        m = re.search(r"/appel-offre/([^/]+)/([^/]+)/([^/]+)/(\d+)/(\d+)", url)
        region      = m.group(1).replace("-", " ").title() if m else ""
        departement = m.group(2).replace("-", " ").title() if m else ""
        ville       = m.group(3).replace("-", " ").title() if m else ""

        # ── Titre ──────────────────────────────────────────────────
        # Sur e-marchespublics le titre est dans "Objet : ..." dans le corps
        titre = (
            _t("h1.avis-title", "h1.marche-title", ".avis-objet h1", ".objet-marche", "h1")
            or _rx(r"Objet\s*:\s*(.+?)(?:Référence acheteur|Type de marché|Procédure|Description|$)")
        )
        if not titre:
            title_tag = soup.find("title")
            titre = title_tag.get_text(strip=True) if title_tag else ""

        # ── Acheteur ───────────────────────────────────────────
        # Première ligne significative avant l'adresse, ou bloc dédié
        acheteur = (
            _t(".acheteur-name", ".nom-pa", ".pouvoir-adjudicateur", ".avis-acheteur")
            or _rx(r"AVIS DE PUBLICITE\s+(.+?)\s*(?:M\.|Mme|Tél|mèl|web|\d{2}\s)")
            or _rx(r"(?:Acheteur|Pouvoir adjudicateur)\s*:\s*(.+?)(?:\n|\r|Tél|mèl)")
        )

        # ── Description ────────────────────────────────────────
        # Champ "Description" explicite sur la fiche
        description = (
            _rx(r"Description\s*:\s*(.+?)(?:Classification CPV|Conditions relatives|Critères|$)")
            or _rx(r"Renseignements complémentaires\s*:\s*(.+?)(?:Instance chargée|Service auprès|Envoi|$)")
        )
        # Fallback : acheteur + localisation
        if not description:
            parts = [p for p in [acheteur, region, departement, ville] if p]
            description = " — ".join(parts)

        # ── Date limite ────────────────────────────────────────
        # Format observé : "Date limite de l'offre : 03/03/2026 à 12h00"
        #                  "Remise des plis : 03/03/26 à 12h00 au plus tard."
        #                  "Clôture : 03/03/2026"
        DATE_RE = r"(\d{1,2}[/\.\-]\d{1,2}[/\.\-]\d{2,4})"
        date_limite = (
            _rx(rf"Date limite de l['\u2019]offre\s*:\s*{DATE_RE}")
            or _rx(rf"[Dd]ate limite[^:]*:\s*{DATE_RE}")
            or _rx(rf"[Rr]emise des plis\s*:\s*{DATE_RE}")
            or _rx(rf"[Cc]l[ôo]ture\s*:\s*{DATE_RE}")
            or _rx(rf"[Dd][ée]p[ôo]t[^:]*:\s*{DATE_RE}")
        )

        # ── Date de publication ────────────────────────────────
        # Format observé : "Envoi à la publication le : 11/02/26"
        date_pub = (
            _rx(rf"[Ee]nvoi [àa] la publication\s*(?:le)?\s*:\s*{DATE_RE}")
            or _rx(rf"[Pp]ubli[ée]{{1,2}}\s*(?:le)?\s*:?\s*{DATE_RE}")
        )

        # ── Type de marché → sujet_ao ──────────────────────────
        # Format observé : "Type de marché : Services"
        type_marche = (
            _rx(r"Type de marché\s*:\s*(.+?)(?:\n|\r|Procédure|Code NUTS|Description)")
            or _rx(r"(?:Nature|Type)\s*(?:du marché|de marché)?\s*:\s*(.+?)(?:\n|\r)")
            or _t(".type-marche", ".typeMarche")
        )

        # ── Pièces jointes ─────────────────────────────────────
        # e-marchespublics expose un onglet DOSSIER avec les fichiers
        # On capture les liens vers fichiers ET les onglets REGLEMENT / DOSSIER
        liens = []
        seen_hrefs = set()
        for a in soup.find_all("a", href=True):
            href = a["href"]
            full_href = urljoin(BASE_URL, href)
            if full_href in seen_hrefs:
                continue
            # Liens vers fichiers téléchargeables
            if any(ext in href.lower() for ext in [".pdf", ".doc", ".docx", ".zip", ".xls", ".xlsx"]):
                seen_hrefs.add(full_href)
                liens.append({
                    "titre"      : a.get_text(strip=True) or "Document",
                    "type_taille": "",
                    "url"        : full_href,
                })
            # Onglets REGLEMENT et DOSSIER sur la même fiche
            elif re.search(r"/(reglement|dossier|dce|rc|cctp|bpu|dpgf)/", href, re.I):
                seen_hrefs.add(full_href)
                label = a.get_text(strip=True) or href.split("/")[-1].upper()
                liens.append({
                    "titre"      : label,
                    "type_taille": "Lien",
                    "url"        : full_href,
                })

        self.pause()

        return {
            "sujet_ao"        : type_marche.strip()[:100] if type_marche else "",
            "titre"           : titre.strip()[:250] if titre else "",
            "description"     : description.strip()[:2000] if description else "",
            "date_publication": date_pub.strip() if date_pub else "",
            "date_limite"     : date_limite.strip() if date_limite else "",
            "lien"            : url,
            "liens"           : liens,
            "source"          : self.TABLE_NAME,
        }

    # ──────────────────────────────────────────────
    # Helpers
    # ──────────────────────────────────────────────

    def _extract_fiche_links(self, soup: BeautifulSoup) -> list[str]:
        links = []
        seen  = set()
        for a in soup.find_all("a", href=True):
            href = a["href"]
            if AO_PATTERN.search(href):
                full = urljoin(BASE_URL, href)
                if full not in seen:
                    seen.add(full)
                    links.append(full)
        return links

    def _log(self, msg: str) -> None:
        import logging
        logging.getLogger(__name__).info(f"[{self.TABLE_NAME}] {msg}")

    def pause(self) -> None:
        """Pause aléatoire pour ce site (throttle plus court que le défaut)."""
        time.sleep(random.uniform(*THROTTLE))