"""
scrapers/place.py — Scraper marches-publics.gouv.fr (PLACE)
=============================================================
Source : https://www.marches-publics.gouv.fr

Endpoint confirmé : GET /?page=Entreprise.EntrepriseAdvancedSearch&AllCons
  → retourne toutes les consultations en cours (HTML, 1880+ résultats)

Pagination : paramètre &startIndex=N (0, 20, 40...)
Recherche mot-clé : paramètre &AllKeywords=formation

Structure d'une ligne résultat observée :
  - Procédure (SAD-A, AO, MAPA...)
  - Catégorie (Services, Fournitures, Travaux)
  - Date publication
  - Référence | Intitulé
  - Objet (description)
  - Organisme + département
  - Date limite de remise des plis

Lien fiche : /?page=Entreprise.EntrepriseDetailConsultation&refConsultation=REF&orgAcronyme=...
"""

import logging
import re
from urllib.parse import urljoin, urlencode

from bs4 import BeautifulSoup

from keywords import KEYWORDS
from scrapers.base import BaseScraper

logger = logging.getLogger(__name__)

BASE_URL   = "https://www.marches-publics.gouv.fr"
SEARCH_URL = f"{BASE_URL}/index.php"

HEADERS = {
    "User-Agent"     : "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0 Safari/537.36",
    "Accept"         : "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "fr-FR,fr;q=0.9",
    "Referer"        : BASE_URL,
}

PAGE_SIZE = 20  # résultats par page


class PlaceScraper(BaseScraper):

    TABLE_NAME = "place"
    BASE_URL   = BASE_URL

    def __init__(self, keywords: list[str] | None = None, **kwargs):
        super().__init__(**kwargs)
        self.keywords = keywords if keywords is not None else KEYWORDS
        self.session.headers.update(HEADERS)

    # ──────────────────────────────────────────────
    # Méthode principale
    # ──────────────────────────────────────────────

    def scrape(self) -> list[dict]:
        all_results: dict[str, dict] = {}  # clé = référence consultation

        for keyword in self.keywords:
            logger.info(f"[{self.TABLE_NAME}] Recherche « {keyword} »")
            results = self._search_keyword(keyword)
            new = 0
            for ao in results:
                uid = ao.get("_ref") or ao.get("lien")
                if uid and uid not in all_results:
                    all_results[uid] = ao
                    new += 1
            if new:
                logger.info(f"[{self.TABLE_NAME}]   → +{new} (total={len(all_results)})")
            self.pause()

        # Nettoie la clé interne
        output = []
        for ao in all_results.values():
            ao.pop("_ref", None)
            output.append(ao)

        return output

    # ──────────────────────────────────────────────
    # Recherche par mot-clé + pagination
    # ──────────────────────────────────────────────

    def _search_keyword(self, keyword: str) -> list[dict]:
        results   = []
        seen_refs = set()
        start     = 0

        while True:
            params = {
                "page"       : "Entreprise.EntrepriseAdvancedSearch",
                "AllCons"    : "",
                "AllKeywords": keyword,
                "startIndex" : start,
                "nb_resultats": PAGE_SIZE,
            }
            url  = f"{SEARCH_URL}?{urlencode(params)}"
            resp = self.get(url)
            if not resp:
                break

            soup  = BeautifulSoup(resp.text, "lxml")
            items = self._parse_results_page(soup)

            if not items:
                break

            added = 0
            for ao in items:
                ref = ao.get("_ref") or ao.get("lien")
                if ref not in seen_refs:
                    seen_refs.add(ref)
                    results.append(ao)
                    added += 1

            # Nombre total de résultats affiché
            total = self._extract_total(soup)
            logger.debug(f"[{self.TABLE_NAME}] start={start} items={len(items)} total={total}")

            if not added or start + PAGE_SIZE >= total:
                break

            start += PAGE_SIZE
            self.pause()

        return results

    # ──────────────────────────────────────────────
    # Parsing d'une page de résultats
    # ──────────────────────────────────────────────

    def _parse_results_page(self, soup: BeautifulSoup) -> list[dict]:
        """
        Structure observée dans le HTML :
        Chaque AO est une ligne de tableau ou un bloc répété contenant :
          Procédure, Catégorie, date pub, Référence|Intitulé, Objet, Organisme, Date limite
        """
        results = []

        # Cherche les lignes du tableau de résultats
        # Les résultats sont dans des <tr> ou des blocs avec classe résultat
        rows = (
            soup.select("table.resultats tbody tr")
            or soup.select("table tbody tr")
            or soup.select(".consultation-result")
            or soup.select(".resultat")
        )

        # Fallback : cherche les liens vers les fiches détail
        if not rows:
            rows = self._fallback_parse(soup)
            return rows

        for row in rows:
            ao = self._parse_row(row)
            if ao:
                results.append(ao)

        return results

    def _fallback_parse(self, soup: BeautifulSoup) -> list[dict]:
        """
        Parsing basé sur les blocs de texte observés dans la réponse.
        Structure observée :
          Procédure\nCatégorie\nJJ\nMois\nANNEE\nRéférence\n|\nIntitulé\nObjet:\nTexte\nOrganisme:\nNom\n(dept)\nDate limite\nJJ\nMois\nANNEE\nHH:MM
        """
        results = []
        text    = soup.get_text(separator="\n", strip=True)
        lines   = [l.strip() for l in text.splitlines() if l.strip()]

        # Cherche les blocs délimités par une référence (pattern : chiffres-chiffres ou texte alphanum)
        # et "Accéder à l'annonce" ou "Voir le détail"

        # Liens vers fiches détail
        fiche_links = {}
        for a in soup.find_all("a", href=True):
            href = a["href"]
            if "EntrepriseDetailConsultation" in href or "refConsultation" in href:
                m = re.search(r"refConsultation=([^&]+)", href)
                if m:
                    ref = m.group(1)
                    fiche_links[ref] = urljoin(BASE_URL, href)

        # Blocs de texte : on cherche les patterns "Objet :" pour délimiter
        # Chaque AO contient "Objet :" suivi de la description
        bloc_starts = [i for i, l in enumerate(lines) if l == "Objet :"]

        MOIS_MAP = {
            "Jan.": "01", "Fév.": "02", "Mars": "03", "Avr.": "04",
            "Mai": "05", "Juin": "06", "Juil.": "07", "Août": "08",
            "Sep.": "09", "Oct.": "10", "Nov.": "11", "Déc.": "12",
        }

        for i, bloc_start in enumerate(bloc_starts):
            # Prend les lignes autour du bloc (avant = métadonnées, après = description)
            start = max(0, bloc_start - 15)
            end   = bloc_starts[i + 1] if i + 1 < len(bloc_starts) else min(len(lines), bloc_start + 30)
            bloc  = lines[start:end]
            bloc_text = "\n".join(bloc)

            def _rx(pattern, text=bloc_text):
                m = re.search(pattern, text, re.S | re.I)
                return m.group(1).strip() if m else ""

            # ── Référence ──────────────────────────────
            reference = _rx(r"([A-Z0-9_\-\.\/]{5,40})\s*\|\s*")
            if not reference:
                continue

            # ── Titre ──────────────────────────────────
            titre = _rx(r"\|\s*\n(.+?)(?:\nObjet|\nOrganisme|$)")
            if not titre:
                # Essai : ligne après le "|"
                for j, l in enumerate(bloc):
                    if l == "|" and j + 1 < len(bloc):
                        titre = bloc[j + 1]
                        break

            # ── Description ────────────────────────────
            description = _rx(r"Objet\s*:\s*\n(.+?)(?:\nOrganisme\s*:|$)")
            description = re.sub(r"\s+", " ", description).strip()

            # ── Organisme ──────────────────────────────
            organisme = _rx(r"Organisme\s*:\s*\n(.+?)(?:\n\(|\nDate|\n\d{1,2}$)")

            # ── Catégorie → sujet ──────────────────────
            sujet_ao = _rx(r"^(Services|Fournitures|Travaux)$")

            # ── Date limite ────────────────────────────
            MOIS_RE = "|".join(re.escape(m) for m in MOIS_MAP)
            date_limite = ""
            m_date = re.search(
                rf"(\d{{1,2}})\s+({MOIS_RE})\s+(\d{{4}})\s+(\d{{2}}:\d{{2}})",
                bloc_text
            )
            if m_date:
                date_limite = f"{m_date.group(1)} {m_date.group(2)} {m_date.group(3)} {m_date.group(4)}"

            # ── Date publication ────────────────────────
            date_pub = ""
            # La date de publication est avant la référence
            m_pub = re.search(
                rf"(\d{{1,2}})\s+({MOIS_RE})\s+(\d{{4}})\s*\n.{{0,100}}{re.escape(reference)}",
                bloc_text, re.S
            )
            if m_pub:
                date_pub = f"{m_pub.group(1)} {m_pub.group(2)} {m_pub.group(3)}"

            # ── Lien fiche ─────────────────────────────
            lien = fiche_links.get(reference, "")
            if not lien:
                # Cherche par référence partielle
                for ref_key, ref_url in fiche_links.items():
                    if reference in ref_key or ref_key in reference:
                        lien = ref_url
                        break

            if not titre:
                continue

            results.append({
                "_ref"            : reference,
                "sujet_ao"        : sujet_ao or "Services",
                "titre"           : titre[:250],
                "description"     : description[:2000],
                "date_publication": date_pub,
                "date_limite"     : date_limite,
                "lien"            : lien or f"{SEARCH_URL}?page=Entreprise.EntrepriseAdvancedSearch&AllCons",
                "liens"           : [],
                "source"          : self.TABLE_NAME,
            })

        return results

    def _parse_row(self, row) -> dict | None:
        """Parse une ligne <tr> du tableau de résultats."""
        cells = row.find_all(["td", "th"])
        if len(cells) < 4:
            return None

        text = row.get_text(separator="\n", strip=True)

        # Lien fiche
        lien = ""
        ref  = ""
        for a in row.find_all("a", href=True):
            href = a["href"]
            if "EntrepriseDetailConsultation" in href or "refConsultation" in href:
                lien = urljoin(BASE_URL, href)
                m = re.search(r"refConsultation=([^&]+)", href)
                ref = m.group(1) if m else lien
                break

        if not lien:
            return None

        def _rx(pattern):
            m = re.search(pattern, text, re.S | re.I)
            return m.group(1).strip() if m else ""

        titre       = _rx(r"\|\s*\n(.+?)(?:\nObjet|\n)")
        description = _rx(r"Objet\s*:\s*\n(.+?)(?:\nOrganisme|$)")
        sujet_ao    = _rx(r"^(Services|Fournitures|Travaux)$")
        date_limite = _rx(r"(\d{1,2}\s+\w+\.?\s+\d{4}\s+\d{2}:\d{2})")

        return {
            "_ref"            : ref,
            "sujet_ao"        : sujet_ao or "Services",
            "titre"           : titre[:250],
            "description"     : description[:2000],
            "date_publication": "",
            "date_limite"     : date_limite,
            "lien"            : lien,
            "liens"           : [],
            "source"          : self.TABLE_NAME,
        }

    # ──────────────────────────────────────────────
    # Helper : total de résultats
    # ──────────────────────────────────────────────

    @staticmethod
    def _extract_total(soup: BeautifulSoup) -> int:
        text = soup.get_text(separator=" ")
        # "Nombre de résultats : 1880"
        m = re.search(r"Nombre de r[ée]sultats\s*:\s*(\d+)", text, re.I)
        if m:
            return int(m.group(1))
        return 0
