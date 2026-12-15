"""
Register zdrojov. Nový zdroj sa pridá sem a hneď funguje — main.py aj
deduplikácia s ním pracujú univerzálne.
"""

from scrapers.feeds import FeedsScraper
from scrapers.freebies import FreebiesScraper
from scrapers.freebies_sk import FreebiesSkScraper
from scrapers.letaky import LetakyScraper
from scrapers.shop_feeds import ShopFeedsScraper
from scrapers.sitemap_hunt import SitemapHuntScraper
from scrapers.zlacnene import ZlacneneScraper

# Kľúč = názov, ktorý sa píše do premennej ENABLED_SCRAPERS.
AVAILABLE_SCRAPERS = {
    "zlacnene": ZlacneneScraper,
    "feeds": FeedsScraper,
    "shop_feeds": ShopFeedsScraper,
    "sitemap": SitemapHuntScraper,
    "freebies": FreebiesScraper,
    "freebies_sk": FreebiesSkScraper,
    "letaky": LetakyScraper,
}
