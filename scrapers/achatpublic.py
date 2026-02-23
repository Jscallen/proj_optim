"""
scrapers/achatpublic.py — Scraper achatpublic.com
==================================================
Source : https://www.achatpublic.com/sdm/ent2/gen/rechercheCsl.action

Formulaire POST HTML classique (pas d'AJAX).
Paramètres observés dans le Payload :
  - searchCslBean.intitule     → mot-clé
  - search-location            → vide
  - searchCslBean.departement  → vide
  - searchCslBean.dlrpStart    → date début (format DD/MM/YYYY)
  - searchCslBean.dlrpEnd      → date fin
  - searchCslBean.procedure    → -1 (toutes procédures)
  - searchCslBean.codeCPV      → vide
  - codeCPV                    → vide

Résultats : HTML avec cartes AO contenant titre, date limite,
organisme, référence, nature, procédure, lieu.
Lien fiche : /sdm/ent2/gen/ficheCsl.action?PCSLID=...
"""

import logging
import re
from datetime import datetime, timedelta
from urllib.parse import urljoin, urlencode

from bs4 import BeautifulSoup

from keywords import KEYWORDS
from scrapers.base import BaseScraper

logger = logging.getLogger(__name__)

BASE_URL   = "https://www.achatpublic.com"
SEARCH_URL = f"{BASE_URL}/sdm/ent2/gen/rechercheCsl.action"
HEADERS    = {
    "User-Agent"  : "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0 Safari/537.36",
    "Accept"      : "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "fr-FR,fr;q=0.9",
    "Referer"     : SEARCH_URL,
    "Origin"      : BASE_URL,
    "Content-Type": "application/x-www-form-urlencoded",
}


class AchatpublicScraper(BaseScraper):

    TABLE_NAME = "achatpublic"
    BASE_URL   = BASE_URL

    def __init__(self, keywords: list[str] | None = None, jours_recents: int = 90, **kwargs):
        super().__init__(**kwargs)
        self.keywords     = keywords if keywords is not None else KEYWORDS
        self.jours_recents = jours_recents

    # ──────────────────────────────────────────────
    # Méthode principale
    # ──────────────────────────────────────────────

    def scrape(self) -> list[dict]:
        date_start = (datetime.now() - timedelta(days=self.jours_recents)).strftime("%d/%m/%Y")

        all_results: dict[str, dict] = {}  # clé = id fiche (PCSLID)

        for keyword in self.keywords:
            logger.info(f"[{self.TABLE_NAME}] Recherche « {keyword} »")
            results = self._search(keyword, date_start)
            new = 0
            for ao in results:
                uid = ao.get("_pcslid") or ao.get("lien")
                if uid and uid not in all_results:
                    all_results[uid] = ao
                    new += 1
            if new:
                logger.info(f"[{self.TABLE_NAME}]   → +{new} nouveaux (total={len(all_results)})")
            self.pause()

        logger.info(f"[{self.TABLE_NAME}] {len(all_results)} fiche(s) uniques à scraper")

        # Phase 2 : visite chaque fiche détail pour récupérer toutes les infos
        output = []
        for uid, meta in all_results.items():
            self.pause()
            ao = self._parse_fiche_detail(meta["lien"])
            if ao:
                output.append(ao)

        return output

    # ──────────────────────────────────────────────
    # Recherche POST + pagination
    # ──────────────────────────────────────────────

    def _search(self, keyword: str, date_start: str) -> list[dict]:
        all_results = []
        seen_ids    = set()
        page        = 0   # achatpublic pagine via &page=N en GET après le POST initial

        payload = {
            "searchCslBean.intitule"   : keyword,
            "search-location"          : "",
            "searchCslBean.departement": "",
            "searchCslBean.dlrpStart"  : date_start,
            "searchCslBean.dlrpEnd"    : "",
            "searchCslBean.procedure"  : "-1",
            "searchCslBean.codeCPV"    : "",
            "codeCPV"                  : "",
        }

        # Page 1 : POST
        try:
            resp = self.session.post(SEARCH_URL, data=payload, headers=HEADERS, timeout=30)
            resp.raise_for_status()
        except Exception as e:
            logger.error(f"[{self.TABLE_NAME}] POST échoué pour « {keyword} » : {e}")
            return []

        soup = BeautifulSoup(resp.text, "lxml")
        results = self._parse_results_page(soup)
        for r in results:
            uid = r.get("_pcslid") or r.get("lien")
            if uid not in seen_ids:
                seen_ids.add(uid)
                all_results.append(r)

        # Nombre total affiché ("26 consultations")
        total = self._extract_total(soup)
        page_size = len(results) if results else 10

        # Pages suivantes : GET avec paramètre page
        if total > page_size and page_size > 0:
            page = 1
            while (page * page_size) < total:
                self.pause()
                page_url = f"{SEARCH_URL}?{urlencode({**payload, 'page': page})}"
                resp_p = self.get(page_url)
                if not resp_p:
                    break
                soup_p   = BeautifulSoup(resp_p.text, "lxml")
                new_results = self._parse_results_page(soup_p)
                if not new_results:
                    break
                added = 0
                for r in new_results:
                    uid = r.get("_pcslid") or r.get("lien")
                    if uid not in seen_ids:
                        seen_ids.add(uid)
                        all_results.append(r)
                        added += 1
                if not added:
                    break
                page += 1

        return all_results

    # ──────────────────────────────────────────────
    # Collecte des URLs de fiches depuis la page résultats
    # ──────────────────────────────────────────────

    def _parse_results_page(self, soup: BeautifulSoup) -> list[dict]:
        """Retourne uniquement les PCSlIDs + URLs de fiches, sans parser le contenu."""
        results = []
        seen = set()
        for a in soup.find_all("a", href=re.compile(r"ficheCsl\.action")):
            href = a["href"]
            lien = urljoin(BASE_URL, href)
            m = re.search(r"PCSLID=([A-Z0-9_]+)", href)
            pcslid = m.group(1) if m else lien
            if pcslid not in seen:
                seen.add(pcslid)
                results.append({"_pcslid": pcslid, "lien": lien})
        return results

    # ──────────────────────────────────────────────
    # Parsing de la fiche détail
    # Structure observée :
    #   Titre (heading principal)
    #   Date limite : "05Déc. 202512 : 00"
    #   Organisme / Référence / Nature / Procédure / Lieu
    #   Description (section dépliable)
    #   Code CPV
    #   PDFs dans tableau Avis
    # ──────────────────────────────────────────────

    def _parse_fiche_detail(self, lien: str) -> dict | None:
        resp = self.get(lien)
        if not resp:
            return None

        soup = BeautifulSoup(resp.text, "lxml")
        text = soup.get_text(separator="\n", strip=True)

        def _rx(pattern, flags=re.S | re.I):
            m = re.search(pattern, text, flags)
            return m.group(1).strip() if m else ""

        # ── Titre ───────────────────────────────────
        titre = ""
        for sel in ["h1", "h2.consultation-title", ".page-title", ".title-consultation"]:
            el = soup.select_one(sel)
            if el:
                t = el.get_text(strip=True)
                # Ignore les titres trop courts ou génériques
                if len(t) > 15 and "achatpublic" not in t.lower():
                    titre = t
                    break
        if not titre:
            # Fallback : première ligne significative avant "Date limite"
            for line in text.splitlines():
                line = line.strip()
                if len(line) > 20 and "Date limite" not in line and "Connexion" not in line:
                    titre = line
                    break

        if not titre:
            return None

        # ── Date limite ─────────────────────────────
        # Structure HTML réelle :
        #   <span class="sdmCardConsult__numberTime">06</span>
        #   <span class="sdmCardConsult__ddyyyy">Mars 2026</span>
        #   <span class="sdmCardConsult__preciseTime">12 : 00</span>
        date_limite = ""
        day   = soup.select_one(".sdmCardConsult__numberTime")
        mois  = soup.select_one(".sdmCardConsult__ddyyyy:not(:first-child)")  # 2e occurrence = mois/année
        heure = soup.select_one(".sdmCardConsult__preciseTime")

        # Récupère tous les sdmCardConsult__ddyyyy — le 1er = "(heure de Paris)", le 2e = "Mars 2026"
        ddyyyy_all = soup.select(".sdmCardConsult__ddyyyy")
        mois_val = ""
        for el in ddyyyy_all:
            t = el.get_text(strip=True).replace("\xa0", " ")
            if re.search(r"\d{4}", t):  # contient une année → c'est le mois+année
                mois_val = t
                break

        if day and mois_val:
            heure_val = heure.get_text(strip=True).replace(" ", "").replace("\xa0", "") if heure else ""
            heure_val = re.sub(r"\s*:\s*", ":", heure_val)
            date_limite = f"{day.get_text(strip=True)} {mois_val} {heure_val}".strip()
        else:
            # Fallbacks texte brut
            MOIS_ABBR = r"(?:Jan\.?|Fév\.?|Mars|Avr\.?|Mai|Juin|Juil\.?|Ao[uû]t|Sep\.?|Oct\.?|Nov\.?|D[ée]c\.?)"
            MOIS_LONG = r"(?:janvier|février|mars|avril|mai|juin|juillet|août|septembre|octobre|novembre|décembre)"
            MOIS_ANY  = rf"(?:{MOIS_ABBR}|{MOIS_LONG})"
            DATE_MOIS = rf"(\d{{1,2}}\s*{MOIS_ANY}\s*\d{{4}}(?:[\s\d:hàH]{{0,12}})?)"
            date_limite = (
                _rx(rf"Date limite de remise des plis\s*:?\s*{DATE_MOIS}")
                or _rx(rf"Date limite[^:]*:\s*{DATE_MOIS}")
                or _rx(rf"fermeture de la salle\s*:\s*{DATE_MOIS}")
                or _rx(r"Date limite[^:]*:\s*(\d{1,2}[/\.\-]\d{1,2}[/\.\-]\d{2,4}[^\n]{0,20})")
            )
            if date_limite:
                date_limite = re.sub(r"\s*:\s*", ":", date_limite)
                date_limite = re.sub(r"\s+", " ", date_limite).strip()

        # ── Champs structurés ───────────────────────
        organisme  = _rx(r"Organisme\s*:\s*(.+?)(?:\n|Référence|Lots)")
        reference  = _rx(r"Référence\s*:\s*([^\n]+)")
        nature     = _rx(r"Nature des prestations\s*:\s*([^\n]+)")
        procedure  = _rx(r"Type de procédure\s*:\s*([^\n]+)")
        lieu       = _rx(r"Lieu d['\u2019]exécution\s*:\s*([^\n]+)")
        cpv        = _rx(r"Code CPV[^\n]*:\s*(\d{8})")
        date_pub   = _rx(r"ouverture de la salle\s*:\s*(\d{1,2}[^\n]{5,30})")

        # ── Description ─────────────────────────────
        # On cherche dans le texte brut (get_text) — pas dans le HTML brut
        # Arrêt avant : Code CPV, Date d'ouverture, "Avis", "Pièces", "Tableau"
        description = _rx(
            r"Description\s*:\s*(.+?)"
            r"(?:Code CPV|Date d['\u2019]ouverture|"
            r"\nAvis\n|\nPi[eè]ces|\nTableau|Tableau d['\u2019]inform|"
            r"Mentions l[ée]gales|CGU|Service clients)"
        )
        # Nettoie les résidus HTML éventuels et les lignes trop courtes
        if description:
            # Supprime les balises HTML résiduelles si le texte en contient
            description = re.sub(r"<[^>]+>", " ", description)
            description = re.sub(r"\s+", " ", description).strip()
        if not description:
            description = " — ".join(p for p in [organisme, nature, procedure, lieu] if p)

        # ── Sujet AO ────────────────────────────────
        sujet_parts = [p for p in [nature, procedure] if p]
        sujet_ao = " — ".join(sujet_parts) if sujet_parts else "Services"

        # ── Pièces jointes ──────────────────────────
        # Sur achatpublic, les PDFs du tableau Avis ont des URLs dynamiques
        # (pas d'extension .pdf) avec un lien texte "Consulter"
        # Structure : <td>4244004 PDF - 1 Mo</td> ... <td><a>Consulter</a></td>
        liens = []
        seen_urls = set()

        # 1. PDFs directs (extension dans l'URL)
        for a in soup.find_all("a", href=True):
            href = a["href"]
            full = urljoin(BASE_URL, href)
            if full in seen_urls:
                continue
            if any(ext in href.lower() for ext in [".pdf", ".doc", ".docx", ".zip"]):
                ext = next((e.lstrip(".").upper() for e in [".pdf",".docx",".doc",".zip"] if e in href.lower()), "")
                txt = a.get_text(strip=True) or href.split("/")[-1]
                liens.append({"titre": txt, "type_taille": ext, "url": full})
                seen_urls.add(full)

        # 2. Tableau Avis : cherche toutes les lignes du tableau
        # Chaque ligne contient : référence, date, type, lien "Consulter"
        for table in soup.find_all("table"):
            rows = table.find_all("tr")
            for row in rows:
                cells = row.find_all("td")
                a_tag = row.find("a", href=True)
                if not a_tag:
                    continue
                href = a_tag["href"]
                full = urljoin(BASE_URL, href)
                if full in seen_urls:
                    continue
                # Récupère le contexte de la ligne pour construire un titre
                row_text = " ".join(c.get_text(strip=True) for c in cells)
                # Détecte les lignes Avis : contiennent une ref numérique, une date, un type
                ref_match = re.search(r"(\d{6,})", row_text)
                type_match = re.search(r"(Original|ATTRIB|Rectif|Prolong|Annul)", row_text, re.I)
                if ref_match or type_match or "Consulter" in row_text:
                    ref   = ref_match.group(1) if ref_match else ""
                    type_ = type_match.group(1) if type_match else "Avis"
                    # Taille si mentionnée "PDF - 1 Mo"
                    taille = re.search(r"(PDF|DOC|ZIP)[^\d]*(\d[\d,\.]+\s*(?:Ko|Mo|Go))", row_text, re.I)
                    type_taille = f"{taille.group(1)} {taille.group(2)}" if taille else "PDF"
                    titre_pj = f"Avis {ref} — {type_}" if ref else f"Avis {type_}"
                    liens.append({"titre": titre_pj, "type_taille": type_taille, "url": full})
                    seen_urls.add(full)

        # 3. Fallback : tout lien contenant "Consulter", "Télécharger", "DCE", "Pièces"
        for a in soup.find_all("a", href=True):
            href = a["href"]
            full = urljoin(BASE_URL, href)
            if full in seen_urls:
                continue
            txt = a.get_text(strip=True)
            if re.search(r"Consulter|T[ée]l[ée]charger|DCE|Pi[eè]ces|R[ée]glement|CCTP", txt, re.I):
                liens.append({"titre": txt, "type_taille": "Lien", "url": full})
                seen_urls.add(full)

        return {
            "sujet_ao"        : sujet_ao[:100],
            "titre"           : titre[:250],
            "description"     : (description or "")[:2000],
            "date_publication": date_pub.strip() if date_pub else "",
            "date_limite"     : date_limite or "",
            "lien"            : lien,
            "liens"           : liens,
            "source"          : self.TABLE_NAME,
        }

    # ──────────────────────────────────────────────
    # Helper : total de résultats affiché
    # ──────────────────────────────────────────────

    @staticmethod
    def _extract_total(soup: BeautifulSoup) -> int:
        # "26 consultations"
        text = soup.get_text(separator=" ")
        m = re.search(r"(\d+)\s+consultation", text, re.I)
        if m:
            return int(m.group(1))
        return 0