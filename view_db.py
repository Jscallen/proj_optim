"""
view_db.py — Visualise le contenu de la base DuckDB dans le terminal
=====================================================================

Usage :
    python view_db.py                     # affiche tout
    python view_db.py opco_atlas          # une table spécifique
    python view_db.py opco_atlas --detail # affiche description + liens
"""

import json
import sys
from pathlib import Path

import duckdb

DB_PATH = Path(__file__).parent / "appels_offres.duckdb"

# Largeurs des colonnes dans l'affichage
COL_WIDTHS = {
    "titre"           : 55,
    "sujet_ao"        : 20,
    "date_publication": 16,
    "date_limite"     : 16,
    "source"          : 14,
}

SEP  = "─"
SEP2 = "═"
W    = 100   # largeur totale du tableau


def truncate(text: str, width: int) -> str:
    """Tronque un texte à la largeur donnée avec '…'."""
    if not text:
        return ""
    text = str(text).replace("\n", " ")
    return text if len(text) <= width else text[: width - 1] + "…"


def print_row(row: dict, detail: bool = False) -> None:
    """Affiche un AO sur une ou plusieurs lignes."""
    titre  = truncate(row.get("titre", ""), COL_WIDTHS["titre"])
    sujet  = truncate(row.get("sujet_ao", ""), COL_WIDTHS["sujet_ao"])
    date_p = truncate(str(row.get("date_publication") or ""), COL_WIDTHS["date_publication"])
    date_l = truncate(str(row.get("date_limite") or ""), COL_WIDTHS["date_limite"])

    print(
        f"  {titre:<55}  {sujet:<20}  "
        f"Pub: {date_p:<12}  Limite: {date_l:<12}"
    )
    print(f"  {SEP * (W - 4)}")

    if detail:
        # Description (max 3 lignes)
        desc = row.get("description", "") or ""
        lignes = [l.strip() for l in desc.splitlines() if l.strip()][:3]
        for l in lignes:
            print(f"    {truncate(l, W - 6)}")
        if lignes:
            print()

        # URL de la fiche
        print(f"    Fiche : {row.get('lien', '')}")

        # Pièces jointes
        liens_raw = row.get("liens", "[]") or "[]"
        try:
            liens = json.loads(liens_raw) if isinstance(liens_raw, str) else liens_raw
        except Exception:
            liens = []

        if liens:
            print(f"    Pièces jointes ({len(liens)}) :")
            for pj in liens:
                print(f"      • {pj.get('titre', '')}  {pj.get('type_taille', '')}")
                print(f"        {pj.get('url', '')}")
        print(f"  {SEP * (W - 4)}")


def view_table(con, table: str, detail: bool) -> None:
    """Affiche tous les AOs d'une table."""
    rows = con.execute(
        f"SELECT * FROM {table} ORDER BY date_limite DESC NULLS LAST"
    ).fetchall()
    cols = [d[0] for d in con.description]
    rows = [dict(zip(cols, r)) for r in rows]

    count = len(rows)

    print()
    print(SEP2 * W)
    print(f"  Table : {table}  ({count} AO(s))")
    print(SEP2 * W)

    if not rows:
        print("  Aucun enregistrement.")
        return

    # En-tête
    print(
        f"\n  {'TITRE':<55}  {'SUJET':<20}  "
        f"{'PUBLICATION':<16}  {'LIMITE':<16}\n"
        f"  {SEP * (W - 4)}"
    )

    for row in rows:
        print_row(row, detail=detail)

    print()


def main():
    args = sys.argv[1:]
    detail = "--detail" in args
    targets = [a for a in args if not a.startswith("--")]

    if not DB_PATH.exists():
        print(f"Base introuvable : {DB_PATH}")
        print("Lance d'abord : python run_scrapers.py")
        sys.exit(1)

    con = duckdb.connect(str(DB_PATH))
    tables = [
        r[0] for r in con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'"
        ).fetchall()
    ]

    if not tables:
        print("La base est vide. Lance : python run_scrapers.py")
        con.close()
        sys.exit(0)

    # Tables à afficher
    if targets:
        tables_to_show = [t for t in targets if t in tables]
        missing = [t for t in targets if t not in tables]
        if missing:
            print(f"Tables inconnues : {missing}")
            print(f"Tables disponibles : {tables}")
        if not tables_to_show:
            con.close()
            sys.exit(1)
    else:
        tables_to_show = tables

    # Récap global
    print()
    print(SEP2 * W)
    print("  Base : appels_offres.duckdb")
    print(SEP2 * W)
    for t in tables:
        n = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        print(f"  {t:<30} {n:>4} AO(s)")

    # Affichage par table
    for table in tables_to_show:
        view_table(con, table, detail)

    con.close()

    if not detail:
        print(f"  Astuce : ajoute --detail pour voir descriptions et pièces jointes")
        print()


if __name__ == "__main__":
    main()
