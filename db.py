"""
db.py — Gestion de la base DuckDB
==================================
- Initialisation des tables (1 par scraper)
- Upsert des AOs (pas de doublon sur l'URL)
- Schéma commun à tous les scrapers

Usage :
    from db import Database
    db = Database()
    db.init_table("opco_atlas")
    db.upsert("opco_atlas", ao_dict)
    db.close()
"""

import json
import hashlib
import logging
from datetime import datetime
from pathlib import Path

import duckdb

logger = logging.getLogger(__name__)

# Chemin vers le fichier DuckDB (à la racine du projet)
DB_PATH = Path(__file__).parent / "appels_offres.duckdb"

# Schéma commun à toutes les tables
SCHEMA = """
    id               TEXT PRIMARY KEY,   -- hash SHA256 de l'URL (déduplication)
    sujet_ao         TEXT,               -- catégorie / type de prestation
    titre            TEXT,
    description      TEXT,
    date_publication DATE,
    date_limite      DATE,
    lien             TEXT,               -- URL de la fiche AO
    liens            TEXT,               -- JSON : liste des pièces jointes {titre, type_taille, url}
    date_scraping    TIMESTAMP,          -- horodatage de la dernière mise à jour
    source           TEXT                -- nom du scraper (ex: "opco_atlas")
"""


def make_id(url: str) -> str:
    """Génère un identifiant unique et stable à partir de l'URL."""
    return hashlib.sha256(url.encode()).hexdigest()


def parse_date(value: str | None) -> str | None:
    """
    Tente de convertir une date texte française en format ISO (YYYY-MM-DD).
    Gère les formats :
      - "2 mars 2026"
      - "05 Déc. 2025 12:00"                      (mois abrégé + heure)
      - "20 octobre 2025 12:47 (heure de Paris)"  (suffixe à ignorer)
    Retourne None si la conversion échoue.
    """
    if not value:
        return None

    # Mois complets ET abrégés (casse ignorée après .lower())
    MOIS = {
        # Formes longues
        "janvier": "01", "février": "02", "mars": "03",
        "avril": "04", "mai": "05", "juin": "06",
        "juillet": "07", "août": "08", "septembre": "09",
        "octobre": "10", "novembre": "11", "décembre": "12",
        # Formes abrégées avec et sans point
        "janv": "01", "janv.": "01",
        "févr": "02", "févr.": "02", "fév": "02", "fév.": "02",
        "avr": "04", "avr.": "04",
        "juil": "07", "juil.": "07",
        "sept": "09", "sept.": "09", "sep": "09", "sep.": "09",
        "oct": "10", "oct.": "10",
        "nov": "11", "nov.": "11",
        "déc": "12", "déc.": "12", "dec": "12", "dec.": "12",
    }

    import re as _re

    # Retire le suffixe "(heure de...)" ou "(heure de Paris)"
    clean = _re.sub(r"\s*\(heure.*", "", value, flags=_re.I).strip()
    # Retire l'heure finale : "12:00", "12h00", "12 : 00"
    clean = _re.sub(r"\s+\d{1,2}\s*[h:]\s*\d{2}\s*$", "", clean).strip()

    parts = clean.lower().split()
    # Format "jour mois année"
    if len(parts) == 3:
        day, month_str, year = parts
        month = MOIS.get(month_str)
        if month:
            try:
                return f"{year}-{month}-{int(day):02d}"
            except ValueError:
                pass

    # Tentative de parsing direct (format ISO ou slash)
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(clean, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue

    logger.warning(f"Date non parsée : '{value}'")
    return None


class Database:
    """Interface vers la base DuckDB."""

    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = db_path
        self.con = duckdb.connect(str(db_path))
        logger.info(f"Base connectée : {db_path}")

    # ──────────────────────────────────────────────
    # Initialisation
    # ──────────────────────────────────────────────

    def init_table(self, table_name: str) -> None:
        """Crée la table si elle n'existe pas déjà."""
        self.con.execute(f"""
            CREATE TABLE IF NOT EXISTS {table_name} (
                {SCHEMA}
            )
        """)
        logger.info(f"Table '{table_name}' prête.")

    def list_tables(self) -> list[str]:
        """Retourne la liste des tables existantes dans la base."""
        result = self.con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'"
        ).fetchall()
        return [row[0] for row in result]

    # ──────────────────────────────────────────────
    # Écriture
    # ──────────────────────────────────────────────

    def upsert(self, table_name: str, ao: dict) -> str:
        """
        Insère ou met à jour un AO dans la table.
        La clé de déduplication est l'id (hash de l'URL).
        Retourne "inserted" ou "updated".
        """
        ao_id = make_id(ao["lien"])

        liens_json = (
            json.dumps(ao.get("liens", []), ensure_ascii=False)
            if isinstance(ao.get("liens"), list)
            else ao.get("liens", "[]")
        )

        now = datetime.now().isoformat()

        # Vérifie si l'enregistrement existe déjà
        exists = self.con.execute(
            f"SELECT id FROM {table_name} WHERE id = ?", [ao_id]
        ).fetchone()

        if exists:
            self.con.execute(f"""
                UPDATE {table_name} SET
                    sujet_ao         = ?,
                    titre            = ?,
                    description      = ?,
                    date_publication = ?,
                    date_limite      = ?,
                    lien             = ?,
                    liens            = ?,
                    date_scraping    = ?,
                    source           = ?
                WHERE id = ?
            """, [
                ao.get("sujet_ao"),
                ao.get("titre"),
                ao.get("description"),
                parse_date(ao.get("date_publication")),
                parse_date(ao.get("date_limite")),
                ao.get("lien"),
                liens_json,
                now,
                ao.get("source"),
                ao_id,
            ])
            return "updated"
        else:
            self.con.execute(f"""
                INSERT INTO {table_name}
                    (id, sujet_ao, titre, description,
                     date_publication, date_limite, lien, liens,
                     date_scraping, source)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, [
                ao_id,
                ao.get("sujet_ao"),
                ao.get("titre"),
                ao.get("description"),
                parse_date(ao.get("date_publication")),
                parse_date(ao.get("date_limite")),
                ao.get("lien"),
                liens_json,
                now,
                ao.get("source"),
            ])
            return "inserted"

    def upsert_many(self, table_name: str, aos: list[dict]) -> dict:
        """
        Upsert une liste d'AOs.
        Retourne un résumé {"inserted": N, "updated": N}.
        """
        stats = {"inserted": 0, "updated": 0}
        for ao in aos:
            result = self.upsert(table_name, ao)
            stats[result] += 1
        logger.info(f"[{table_name}] {stats['inserted']} insérés, {stats['updated']} mis à jour.")
        return stats

    # ──────────────────────────────────────────────
    # Lecture
    # ──────────────────────────────────────────────

    def fetch_all(self, table_name: str, active_only: bool = True) -> list[dict]:
        """
        Retourne les AOs d'une table sous forme de liste de dicts.
        Par défaut (active_only=True), exclut les AOs dont la date limite est dépassée.
        """
        where = "WHERE date_limite >= CURRENT_DATE OR date_limite IS NULL" if active_only else ""
        rows = self.con.execute(
            f"SELECT * FROM {table_name} {where} ORDER BY date_limite ASC"
        ).fetchall()
        cols = [desc[0] for desc in self.con.description]
        return [dict(zip(cols, row)) for row in rows]

    def count(self, table_name: str) -> int:
        """Retourne le nombre d'AOs dans une table."""
        return self.con.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()[0]

    # ──────────────────────────────────────────────
    # Fermeture
    # ──────────────────────────────────────────────

    def close(self) -> None:
        self.con.close()
        logger.info("Connexion DuckDB fermée.")

    # Support du context manager
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()