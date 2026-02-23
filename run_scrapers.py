"""
run_scrapers.py — Lance tous les scrapers et stocke les résultats en DuckDB
============================================================================

Usage :
    # Lancer tous les scrapers
    python run_scrapers.py

    # Lancer un scraper spécifique par son nom de table
    python run_scrapers.py opco_atlas

    # Voir les stats de la base sans scraper
    python run_scrapers.py --stats
"""

import logging
import sys
from datetime import datetime

from db import Database
from scrapers import ALL_SCRAPERS

# ──────────────────────────────────────────────
# Logging
# ──────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)


# ──────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────

def print_separator(char: str = "─", width: int = 55) -> None:
    print(char * width)


def print_stats(db: Database) -> None:
    """Affiche le nombre d'AOs par table."""
    print_separator()
    print("  Stats de la base DuckDB")
    print_separator()
    tables = db.list_tables()
    if not tables:
        print("  Aucune table trouvée.")
    for table in tables:
        count = db.count(table)
        print(f"  {table:<25} {count:>5} AO(s)")
    print_separator()


def run_scraper(scraper_class, db: Database) -> dict:
    """
    Instancie un scraper, lance le scraping et stocke les résultats.
    Retourne un résumé des stats.
    """
    scraper = scraper_class()
    table   = scraper.TABLE_NAME

    # Initialise la table si elle n'existe pas
    db.init_table(table)

    # Scraping
    start = datetime.now()
    aos   = scraper.run()
    elapsed = (datetime.now() - start).total_seconds()

    # Stockage avec déduplication
    stats = db.upsert_many(table, aos)
    stats["total"]   = len(aos)
    stats["elapsed"] = round(elapsed, 1)
    stats["table"]   = table

    return stats


# ──────────────────────────────────────────────
# Point d'entrée
# ──────────────────────────────────────────────

def main():
    args = sys.argv[1:]

    print_separator("=")
    print("  Scraper Appels d'Offres — Lanceur")
    print_separator("=")
    print()

    with Database() as db:

        # ── Mode stats uniquement ───────────────
        if "--stats" in args:
            print_stats(db)
            return

        # ── Sélection des scrapers à lancer ─────
        scrapers_to_run = []

        if args:
            # Filtre par nom de table passé en argument
            names = [a for a in args if not a.startswith("--")]
            for cls in ALL_SCRAPERS:
                if cls.TABLE_NAME in names:
                    scrapers_to_run.append(cls)
            if not scrapers_to_run:
                print(f"Aucun scraper trouvé pour : {names}")
                print(f"Scrapers disponibles : {[c.TABLE_NAME for c in ALL_SCRAPERS]}")
                sys.exit(1)
        else:
            scrapers_to_run = ALL_SCRAPERS

        # ── Lancement ───────────────────────────
        total_inserted = 0
        total_updated  = 0

        for scraper_class in scrapers_to_run:
            print_separator()
            print(f"  Scraper : {scraper_class.TABLE_NAME}")
            print_separator()

            try:
                stats = run_scraper(scraper_class, db)
                print(
                    f"  Récupérés : {stats['total']}"
                    f"  |  Nouveaux : {stats['inserted']}"
                    f"  |  Mis à jour : {stats['updated']}"
                    f"  |  Durée : {stats['elapsed']}s"
                )
                total_inserted += stats["inserted"]
                total_updated  += stats["updated"]

            except Exception as e:
                logger.error(f"Erreur sur {scraper_class.TABLE_NAME} : {e}", exc_info=True)

        # ── Résumé final ────────────────────────
        print()
        print_separator("=")
        print(f"  Terminé — Nouveaux : {total_inserted}  |  Mis à jour : {total_updated}")
        print_separator("=")
        print()
        print_stats(db)


if __name__ == "__main__":
    main()
