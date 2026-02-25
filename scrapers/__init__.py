"""
scrapers/ — Package des scrapers d'appels d'offres
====================================================
Pour ajouter un nouveau scraper :
  1. Créer scrapers/mon_site.py avec une classe héritant de BaseScraper
  2. L'importer ici dans ALL_SCRAPERS

Exemple :
    from scrapers.mon_site import MonSiteScraper
    ALL_SCRAPERS.append(MonSiteScraper)
"""

from scrapers.opco_atlas import OpcoAtlasScraper
from scrapers.opco_mobilites import OpcoMobilitesScraper
from scrapers.opco_ep import OpcoEpScraper
from scrapers.emarchespublics import EmarchespublicsScraper
from scrapers.lopcommerce import LopcommerceScraper
from scrapers.achatpublic import AchatpublicScraper
from scrapers.marches_publics import MarchesPublicsScraper
from scrapers.place import PlaceScraper
from scrapers.francemarches import FranceMarchesScraper

# Liste de tous les scrapers actifs
# run_scrapers.py itère sur cette liste pour tout lancer d'un coup
ALL_SCRAPERS = [
    OpcoAtlasScraper,
    OpcoMobilitesScraper,
    OpcoEpScraper,
    EmarchespublicsScraper,
    LopcommerceScraper,
    AchatpublicScraper,
    MarchesPublicsScraper,
    PlaceScraper,
    FranceMarchesScraper,
]