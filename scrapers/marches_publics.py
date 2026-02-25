"""
scrapers/marches_publics.py — Scraper marches-publics.info
============================================================
Adapté depuis le script original qui fonctionnait.

Endpoint : POST https://www.marches-publics.info/Annonces/lister
URLs fiches : /Annonces/MPI*.htm

Adapté pour :
  - Hériter de BaseScraper
  - Utiliser keywords.py
  - Retourner le format commun du projet
  - Déduplication via DuckDB
"""

import logging
import re
import unicodedata
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from keywords import KEYWORDS
from scrapers.base import BaseScraper

logger = logging.getLogger(__name__)

BASE_URL  = "https://www.marches-publics.info"
LIST_PATH = "/Annonces/lister"
LIST_URL  = BASE_URL + LIST_PATH

HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64; rv:127.0) Gecko/20100101 Firefox/127.0",
    "Accept"    : "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Referer"   : LIST_URL,
    "Origin"    : BASE_URL,
}

BASE_PAYLOAD = {
    "IDE"       : "EC",
    "IDN"       : "X",
    "IDP"       : "X",
    "IDR"       : "",
    "listeCPV"  : "",
    "annee"     : "X",
    "Rechercher": "Rechercher",
}


def _norm(s: str) -> str:
    """Normalise une chaîne : minuscules, sans accents, espaces normalisés."""
    if not s:
        return ""
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return " ".join(s.split()).lower()


class MarchesPublicsScraper(BaseScraper):

    TABLE_NAME = "marches_publics"
    BASE_URL   = BASE_URL

    def __init__(self, keywords: list[str] | None = None, **kwargs):
        super().__init__(**kwargs)
        self.keywords = keywords if keywords is not None else KEYWORDS
        self.session.headers.update(HEADERS)

    # ──────────────────────────────────────────────
    # Méthode principale
    # ──────────────────────────────────────────────

    def scrape(self) -> list[dict]:
        # Initialise la session (cookies)
        self.session.get(LIST_URL, timeout=20)

        all_urls: dict[str, bool] = {}

        for keyword in self.keywords:
            urls = self._collect_urls(keyword)
            new  = sum(1 for u in urls if u not in all_urls)
            all_urls.update({u: True for u in urls})
            if new:
                logger.info(f"[{self.TABLE_NAME}] « {keyword} » → +{new} (total={len(all_urls)})")
            self.pause()

        logger.info(f"[{self.TABLE_NAME}] {len(all_urls)} URL(s) uniques à scraper")

        results = []
        for url in all_urls:
            ao = self._parse_fiche(url)
            if ao:
                results.append(ao)
            self.pause()

        return results

    # ──────────────────────────────────────────────
    # Collecte des URLs via POST
    # ──────────────────────────────────────────────

    def _collect_urls(self, keyword: str) -> list[str]:
        payload = {**BASE_PAYLOAD, "txtLibre": keyword}
        try:
            resp = self.session.post(LIST_URL, data=payload, timeout=30)
            resp.raise_for_status()
        except Exception as e:
            logger.error(f"[{self.TABLE_NAME}] POST échoué pour « {keyword} » : {e}")
            return []

        if "Veuillez préciser votre recherche" in resp.text:
            logger.warning(f"[{self.TABLE_NAME}] Recherche trop large : « {keyword} »")
            return []

        ids = re.findall(r"/Annonces/(MPI[^\"]+?\.htm)", resp.text)
        return [urljoin(BASE_URL + "/Annonces/", path) for path in dict.fromkeys(ids)]

    # ──────────────────────────────────────────────
    # Parsing d'une fiche
    # ──────────────────────────────────────────────

    def _parse_fiche(self, url: str) -> dict | None:
        resp = self.get(url)
        if not resp:
            return None

        soup = BeautifulSoup(resp.text, "lxml")
        text = soup.get_text(" ", strip=True)

        def _rx(pattern, flags=0):
            m = re.search(pattern, text, flags)
            return m.group(1).strip() if m else ""

        # ── Titre ──────────────────────────────────
        titre = _rx(r"Objet\s+(.+?)\s+Référence")
        if not titre:
            return None

        # ── Acheteur ───────────────────────────────
        lines = text.split("Objet")[0].splitlines()
        acheteur = lines[1].strip() if len(lines) > 1 else ""

        # ── Description ────────────────────────────
        description = _rx(r"Description\s+(.+?)\s+(?:Il s'agit|Code CPV|CPV)", re.S)
        if not description:
            description = _rx(r"Description\s+(.+?)(?:\n\n|\Z)", re.S)

        # ── Date limite ────────────────────────────
        # get_text(" ", strip=True) remplace les \n par des espaces → [^\n] ne matche jamais.
        # On extrait uniquement la date DD/MM/YY(YY) et on la normalise en DD/MM/YYYY
        # pour être compatible avec parse_date() de db.py.
        _dl_match = re.search(
            r"(?:Remise des offres le|Date limite[^:]*:)\s*(\d{1,2})[/\.\-](\d{2})[/\.\-](\d{2,4})",
            text,
        )
        if _dl_match:
            j, mo, an = _dl_match.group(1), _dl_match.group(2), _dl_match.group(3)
            if len(an) == 2:
                an = "20" + an
            date_limite = f"{j.zfill(2)}/{mo}/{an}"
        else:
            date_limite = None

        # ── Date de publication ─────────────────────
        date_pub = _rx(r"(?:Publi[ée]|Date de publication)[^\d]*(\d{1,2}/\d{2}/\d{2,4})")

        # ── Référence → sujet_ao ────────────────────
        reference = _rx(r"Référence\s+([A-Z0-9/_\-\.]+)")
        cpv       = _rx(r"Code CPV principal\s+(\d+)")
        sujet_ao  = f"CPV {cpv}" if cpv else reference or "Marché public"

        # ── Lien DCE ───────────────────────────────
        dce_links = self._extract_dce_links(soup, url)
        liens = []
        seen_urls: set[str] = set()
        for dce_url in dce_links[:3]:
            liens.append({
                "titre"      : "Dossier de Consultation des Entreprises",
                "type_taille": "DCE",
                "url"        : dce_url,
            })
            seen_urls.add(dce_url)

        # Pièces jointes — 3 critères sur href ou libellé :
        #   1. Extension connue (.pdf .doc .docx .zip)
        #   2. Chemin évocateur dans le href (mpiaws, telechar, download…)
        #   3. Libellé du lien évocateur (règlement, CCAP, CCTP, BPU…)
        HREF_KEYWORDS = ("telechar", "download", "fichier", "mpiaws", "document")
        LABEL_KEYWORDS = (
            "règlement", "reglement", "cahier", "ccap", "cctp", "bpu", "dpgf",
            "acte d'engagement", "annexe", "pièce", "piece", "dce",
            "avis", "notice", "programme", "bordereau", "rc ",
        )

        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            if not href or href.startswith("#") or href.startswith("javascript"):
                continue
            label = a.get_text(strip=True)
            full  = urljoin(BASE_URL, href)
            if full in seen_urls:
                continue

            href_l  = href.lower()
            label_l = _norm(label)
            has_ext  = any(ext in href_l for ext in (".pdf", ".doc", ".docx", ".zip"))
            has_href = any(k in href_l for k in HREF_KEYWORDS)
            has_lbl  = any(k in label_l for k in LABEL_KEYWORDS)

            if not (has_ext or has_href or has_lbl):
                continue

            seen_urls.add(full)
            ext = next(
                (e.lstrip(".").upper() for e in (".pdf", ".docx", ".doc", ".zip")
                 if e in href_l),
                "",
            )
            liens.append({
                "titre"      : label or href.split("/")[-1],
                "type_taille": ext,
                "url"        : full,
            })

        desc_parts = [p for p in [acheteur, description[:300] if description else ""] if p]

        return {
            "sujet_ao"        : sujet_ao,
            "titre"           : titre[:250],
            "description"     : " — ".join(desc_parts)[:2000],
            "date_publication": date_pub,
            "date_limite"     : date_limite,
            "lien"            : url,
            "liens"           : liens,
            "source"          : self.TABLE_NAME,
        }

    # ──────────────────────────────────────────────
    # Extraction liens DCE (repris du script original)
    # ──────────────────────────────────────────────

    def _extract_dce_links(self, soup: BeautifulSoup, page_url: str) -> list[str]:
        TARGET = _norm("Dossier de Consultation des Entreprises")
        links_primary = []
        links_fallback = set()

        candidates = soup.find_all(["a", "button"])

        # Match exact du libellé
        for tag in candidates:
            text_bits = [
                tag.get_text(" ", strip=True),
                tag.get("title"),
                tag.get("aria-label"),
            ]
            if any(_norm(t) == TARGET for t in text_bits if t):
                href = (tag.get("href") or "").strip()
                if href:
                    links_primary.append(urljoin(page_url, href))
                onclick = tag.get("onclick") or ""
                for pattern in [
                    r"window\.open\(['\"]([^'\"]+)['\"]",
                    r"window\.location\s*=\s*['\"]([^'\"]+)['\"]",
                    r"location\.href\s*=\s*['\"]([^'\"]+)['\"]",
                ]:
                    m = re.search(pattern, onclick)
                    if m:
                        links_primary.append(urljoin(page_url, m.group(1)))

        # Fallback
        if not links_primary:
            for tag in candidates:
                href    = (tag.get("href") or "").strip()
                txt     = tag.get_text(" ", strip=True)
                onclick = tag.get("onclick") or ""
                blob    = " ".join([href, txt, onclick]).lower()
                if any(k in blob for k in ("dce", "dossier de consultation", "telecharg", "download")):
                    if href:
                        links_fallback.add(urljoin(page_url, href))
                    for pattern in [
                        r"window\.open\(['\"]([^'\"]+)['\"]",
                        r"window\.location\s*=\s*['\"]([^'\"]+)['\"]",
                    ]:
                        m = re.search(pattern, onclick)
                        if m:
                            links_fallback.add(urljoin(page_url, m.group(1)))

        scored = links_primary if links_primary else list(links_fallback)

        def score(u: str):
            ul = u.lower()
            return (0 if "dce" in ul else 1 if ("telecharg" in ul or "download" in ul) else 2, len(u))

        return sorted(dict.fromkeys(scored), key=score)