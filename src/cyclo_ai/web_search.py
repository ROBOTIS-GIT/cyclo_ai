"""Read-only searches of the public ROBOTIS Docs sitemap and shop catalogs."""

import json
import re
from html.parser import HTMLParser
from urllib.parse import unquote, urlencode, urljoin, urlsplit
from xml.etree import ElementTree

import httpx

from .dynamixel.cancellation import checkpoint
from .shop_details import shop_details
from .source_cache import CacheMiss

SHOPS = {
    "korea": "https://shop-kr.robotis.com",
    "international": "https://shop-global.robotis.com",
    "america": "https://robotis.us",
    "japan": "https://e-shop.robotis.co.jp",
}
SITEMAP = "https://docs.robotis.com/sitemap.xml"
PER_SITE = 12


def search_url(site, query):
    if site == "america":
        return (
            SHOPS[site]
            + "/search/suggest.json?"
            + urlencode({"q": query, "resources[type]": "product"})
        )
    if site == "japan":
        return SHOPS[site] + "/list.php?" + urlencode({"keyword": query})
    return (
        SHOPS[site]
        + "/model/search.php?"
        + urlencode({"sfl": "wr_subject||wr_content", "sop": "and", "stx": query})
    )


class Products(HTMLParser):
    """Read only product names inside the result list. Ignore recommendations."""

    def __init__(self, japan):
        super().__init__()
        self.list_class, self.title_class, self.empty_class = (
            ("__list", "__title", "__no-result")
            if japan
            else ("search-products", "search-product-name", "search-empty")
        )
        self.inside = self.empty = False
        self.href = self.title_tag = None
        self.items = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").split()
        if self.list_class in classes:
            self.inside = True
        if self.inside:
            if self.empty_class in classes:
                self.empty = True
            elif tag == "a":
                self.href = attrs.get("href")
            elif self.href and self.title_class in classes:
                self.title_tag = tag
                self.text = []

    def handle_data(self, data):
        if self.title_tag:
            self.text.append(data)

    def handle_endtag(self, tag):
        if tag == self.title_tag:
            self.items.append(("".join(self.text), self.href))
            self.title_tag = None
        if tag == "a":
            self.href = self.title_tag = None
        if tag == "section":
            self.inside = False


def shop_results(site, body):
    if site == "america":
        products = json.loads(body)["resources"]["results"]["products"]
        if not isinstance(products, list):
            raise ValueError("Unrecognized suggestions")
        items = [(p["title"], p["url"]) for p in products]
        route = r"/products/[A-Za-z0-9_-]+"
    else:
        parser = Products(site == "japan")
        parser.feed(body.decode("utf-8"))
        parser.close()
        if not parser.items and not parser.empty:
            raise ValueError("Unrecognized product list")
        items = parser.items
        route = r"/product\.php\?id=[0-9]+" if site == "japan" else r"/shop/item\.php\?it_id=[\w-]+"

    results = {}
    origin = SHOPS[site]
    for title, href in items:
        if not isinstance(title, str) or not isinstance(href, str):
            continue
        url = urljoin(origin, href)
        if site == "america":
            url = url.split("?")[0]
        title = " ".join(title.split())[:200]
        if title and len(url) <= 512 and re.fullmatch(re.escape(origin) + route, url):
            results[url] = title
    if items and not results:
        raise ValueError("No valid product URLs")
    return results


def docs_results(body):
    try:
        root = ElementTree.fromstring(body)
    except ElementTree.ParseError as exc:
        raise ValueError("Unrecognized sitemap") from exc
    urls = [
        loc.text
        for loc in root.findall("{*}url/{*}loc")
        if loc.text
        and len(loc.text) <= 512
        and loc.text.startswith("https://docs.robotis.com/docs/")
    ]
    if not urls:
        raise ValueError("Unrecognized sitemap")
    results = {}
    for url in urls:
        path = unquote(urlsplit(url).path).strip("/")
        results[url] = path.removeprefix("docs/").replace("_", " ").replace("/", " / ")
    return results


def lookup(site, query, reader, limit=PER_SITE, detail="compact"):
    url = search_url(site, query)
    status = {"site": site, "url": url}
    if site in ("korea", "international") and not 2 <= len(query) <= 20:
        return [], dict(status, error="This shop accepts 2 to 20 characters.")
    checkpoint()
    try:
        body = reader(url)
    except CacheMiss:
        raise
    except (httpx.HTTPError, OSError, ValueError):
        return [], dict(status, error="Could not retrieve the official search results.")
    try:
        results = shop_results(site, body)
    except (ValueError, LookupError, TypeError, RecursionError):
        return [], dict(status, error="Could not parse the official search results.")
    rows = []
    for link, title in list(results.items())[:limit]:
        row = {"title": title, "url": link, "coverage": "discovered-only", "execution": "none"}
        row.update(family="shop", region=site)
        rows.append(row)
    shop_details(site, body, rows, reader, detail)
    return rows, dict(status, returned=len(rows), truncated=len(results) > limit)
