"""
scrapers/lopcommerce.py — Scraper L'Opcommerce
===============================================
Source : https://www.lopcommerce.com/partenaire/appels-d-offres/consulter-nos-appels-d-offres/

Site HTML statique — tout est sur une seule page, pas de sous-pages.
Pas de mots-clés nécessaires.

Structure observée sur la page :
  Chaque AO est un bloc contenant :
    - Tag scope     : "National" ou nom de branche
    - Titre         : texte en gras (souvent "Marché public n°..." ou nom de l'AO)
    - Description   : paragraphe de présentation
    - Date limite   : "Date limite de réponse : 06 mars 2026 à 12:00"
    - Liens         : PDF, DOCX, ou liens externes (achatpublic.com, etc.)
"""

import logging
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from scrapers.base import BaseScraper

logger = logging.getLogger(__name__)

BASE_URL = "https://www.lopcommerce.com"
LIST_URL = f"{BASE_URL}/partenaire/appels-d-offres/consulter-nos-appels-d-offres/"

# Pattern date : "06 mars 2026" ou "06/03/2026"
DATE_MOIS = r"\d{1,2}\s+(?:janvier|février|mars|avril|mai|juin|juillet|août|septembre|octobre|novembre|décembre)\s+\d{4}"
DATE_ISO  = r"\d{1,2}[/\.\-]\d{1,2}[/\.\-]\d{2,4}"
DATE_ANY  = rf"(?:{DATE_MOIS}|{DATE_ISO})"


class LopcommerceScraper(BaseScraper):

    TABLE_NAME = "lopcommerce"
    BASE_URL   = BASE_URL

    # ──────────────────────────────────────────────
    # Méthode principale
    # ──────────────────────────────────────────────

    def scrape(self) -> list[dict]:
        resp = self.get(LIST_URL)
        if not resp:
            return []

        return self._parse_page(resp.text)

    # ──────────────────────────────────────────────
    # Parsing de la page
    # ──────────────────────────────────────────────

    def _parse_page(self, html: str) -> list[dict]:
        """
        Parse la page unique des AOs.
        Les AOs sont dans le bloc principal .main-content (ou équivalent).
        Chaque AO est séparé par un tag de scope ("National", nom de branche).
        """
        soup = BeautifulSoup(html, "lxml")

        # On isole le bloc de contenu principal
        # (enlève nav, header, footer pour ne pas polluer)
        for tag in soup.find_all(["nav", "header", "footer", "aside"]):
            tag.decompose()

        # Cherche la section AOs : le texte "Vous trouverez ci-dessous"
        # puis on prend tout ce qui suit
        main = None
        for sel in ["main", ".container", "article", "#content", ".page-content"]:
            el = soup.select_one(sel)
            if el and "appels d'offres" in el.get_text(separator=" ", strip=True).lower():
                main = el
                break
        if not main:
            main = soup.body

        # Extraction du texte brut pour les regex
        full_text = main.get_text(separator="\n", strip=True)

        # ── Découpage en blocs d'AOs ────────────────
        # On détecte les blocs en cherchant les lignes "National" ou nom de branche
        # suivies d'un titre, d'une description et d'une date limite
        results = []

        # Stratégie : on cherche les sections via les balises <strong> ou <b>
        # qui contiennent le titre, précédées d'un tag de scope
        # Fallback : parsing ligne par ligne du texte brut

        # On récupère tous les liens de la page pour les associer aux AOs
        all_links = []
        for a in main.find_all("a", href=True):
            href = a["href"]
            text = a.get_text(strip=True)
            full = urljoin(BASE_URL, href) if href.startswith("/") else href
            all_links.append({"text": text, "url": full, "href": href})

        # Découpage par blocs : on split le texte sur les patterns de scope
        # Un AO commence typiquement par "National" ou un nom de branche sur sa propre ligne,
        # suivi du titre puis de la description et de la date
        SCOPE_PATTERN = re.compile(
            r"^(National|R[ée]gional|Branche\s.+|[A-Z][^a-z\n]{5,80})$",
            re.MULTILINE
        )

        # Extraction structurée bloc par bloc depuis le texte brut
        # On cherche les marqueurs "Date limite de réponse"
        ao_blocks = re.split(
            r"\n(?=(?:National|R[ée]gional|Branche\b))",
            full_text,
            flags=re.IGNORECASE
        )

        for block in ao_blocks:
            block = block.strip()
            if not block or "Date limite" not in block:
                continue

            ao = self._parse_block(block, all_links)
            if ao:
                results.append(ao)

        logger.info(f"[{self.TABLE_NAME}] {len(results)} AO(s) parsés")
        return results

    # ──────────────────────────────────────────────
    # Parsing d'un bloc texte → dict AO
    # ──────────────────────────────────────────────

    def _parse_block(self, block: str, all_links: list[dict]) -> dict | None:
        """
        Extrait les infos d'un bloc texte correspondant à un AO.
        """
        lines = [l.strip() for l in block.splitlines() if l.strip()]
        if not lines:
            return None

        def _rx(pattern, text=block):
            m = re.search(pattern, text, re.S | re.I)
            return m.group(1).strip() if m else ""

        # ── Scope / sujet ───────────────────────────
        # Première ligne : "National", "Régional", "Branche des..."
        sujet_ao = lines[0] if lines else ""

        # ── Titre ───────────────────────────────────
        # Ligne qui contient "Marché public" ou la ligne après le scope
        titre = ""
        for line in lines[1:4]:
            if len(line) > 10 and not re.match(r"Date limite|Consulter|Télécharger", line, re.I):
                titre = line
                break

        if not titre:
            return None

        # ── Description ─────────────────────────────
        # Tout ce qui est entre le titre et "Date limite"
        desc_lines = []
        in_desc = False
        for line in lines:
            if line == titre:
                in_desc = True
                continue
            if re.match(r"Date limite", line, re.I):
                break
            if in_desc and len(line) > 20:
                desc_lines.append(line)
        description = " ".join(desc_lines[:5])  # max 5 lignes

        # ── Date limite ─────────────────────────────
        date_limite = _rx(rf"Date limite de r[ée]ponse\s*:\s*({DATE_ANY})")

        # ── Liens associés ───────────────────────────
        # On cherche les liens qui correspondent à cet AO
        # en regardant les textes "Consulter", "Télécharger" dans le bloc
        liens = []
        link_patterns = re.findall(
            r"(Consulter[^\n]*|T[ée]l[ée]charger[^\n]*)",
            block, re.I
        )

        for pattern_text in link_patterns:
            # Cherche le lien correspondant dans all_links
            for link in all_links:
                if (
                    link["text"] and
                    any(kw in link["text"].lower() for kw in
                        ["consulter", "télécharger", "dossier", "cahier", "référentiel", "candidature"])
                    and link["url"] not in [l["url"] for l in liens]
                ):
                    ext = self._guess_type(link["href"])
                    liens.append({
                        "titre"      : link["text"],
                        "type_taille": ext,
                        "url"        : link["url"],
                    })

        # Déduplique les liens
        seen_urls = set()
        liens_uniq = []
        for l in liens:
            if l["url"] not in seen_urls:
                seen_urls.add(l["url"])
                liens_uniq.append(l)

        return {
            "sujet_ao"        : sujet_ao,
            "titre"           : titre[:250],
            "description"     : description[:2000],
            "date_publication": "",
            "date_limite"     : date_limite,
            "lien"            : LIST_URL,
            "liens"           : liens_uniq,
            "source"          : self.TABLE_NAME,
        }

    # ──────────────────────────────────────────────
    # Helper
    # ──────────────────────────────────────────────

    @staticmethod
    def _guess_type(href: str) -> str:
        href_low = href.lower()
        for ext in [".pdf", ".docx", ".doc", ".xlsx", ".xls", ".zip"]:
            if ext in href_low:
                return ext.lstrip(".").upper()
        return "Lien"
