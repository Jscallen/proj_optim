from scrapers.opco_atlas import OpcoAtlasScraper
from scrapers.opco_mobilites import OpcoMobilitesScraper
from scrapers.opco_ep import OpcoEpScraper
from scrapers.emarchespublics import EmarchespublicsScraper
from scrapers.lopcommerce import LopcommerceScraper
from scrapers.achatpublic import AchatpublicScraper
from scrapers.marches_publics import MarchesPublicsScraper
from scrapers.place import PlaceScraper
##from scrapers.francemarches import FranceMarchesScraper

ALL_SCRAPERS = [
    OpcoAtlasScraper,
    OpcoMobilitesScraper,
    OpcoEpScraper,
    EmarchespublicsScraper,
    LopcommerceScraper,
    AchatpublicScraper,
    MarchesPublicsScraper,
    PlaceScraper,
    ##FranceMarchesScraper,
]