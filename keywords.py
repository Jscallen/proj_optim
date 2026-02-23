"""
keywords.py — Chargement des mots-clés partagés entre les scrapers
===================================================================
Les mots-clés sont définis dans keywords.json à la racine du projet.
Ce module est importé par tous les scrapers qui en ont besoin.

Usage :
    from keywords import KEYWORDS
    for kw in KEYWORDS:
        ...
"""

import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

KEYWORDS_FILE = Path(__file__).parent / "keywords.json"


def load_keywords() -> list[str]:
    """
    Charge et retourne la liste des mots-clés depuis keywords.json.
    Lève une erreur claire si le fichier est introuvable ou mal formé.
    """
    if not KEYWORDS_FILE.exists():
        raise FileNotFoundError(
            f"Fichier de mots-clés introuvable : {KEYWORDS_FILE}\n"
            "Crée keywords.json à la racine du projet."
        )

    with open(KEYWORDS_FILE, encoding="utf-8") as f:
        data = json.load(f)

    keywords = data.get("keywords", [])

    if not keywords:
        logger.warning("keywords.json est vide — aucun mot-clé chargé.")
    else:
        logger.info(f"{len(keywords)} mot(s)-clé(s) chargé(s) : {keywords}")

    return keywords


# Chargé une seule fois à l'import
KEYWORDS: list[str] = load_keywords()
