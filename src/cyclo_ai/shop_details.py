"""Extract prices only from identifiable shop listings and product pages."""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from html.parser import HTMLParser
from urllib.parse import urlsplit

import httpx

from .dynamixel.cancellation import checkpoint

MAX_PRODUCTS = 3


class ProductPage(HTMLParser):
    """Korean and international listings use the same item form."""

    def __init__(self):
        super().__init__()
        self.sku = self.price = self.currency = None
        self.orderable = False

    def handle_starttag(self, tag, attrs):
        if tag != "input":
            return
        attrs = dict(attrs)
        value = attrs.get("value") or ""
        if attrs.get("name") == "it_id[]":
            self.sku = value
        if attrs.get("id") == "it_price" and re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,4})?", value):
            self.price = value
        if attrs.get("id") == "current_currency" and re.fullmatch("[a-zA-Z]{3}", value):
            self.currency = value.upper()
        if attrs.get("id") == "sit_btn_buy" and "disabled" not in attrs:
            self.orderable = True


def variants(html):
    # Japan publishes separate prices and stock for each connector variant.
    rows = []
    for block in re.findall(r'<tr class="__item [^"]*">(.*?)</tr>', html, re.DOTALL):
        name = re.search(r'<h2 class="__name">\s*([^<]+)</h2>', block)
        if not name:
            continue
        row = {"title": name[1].strip()[:200], "currency": "JPY"}
        price = re.search(r'<span class="c-tax-price [^"]*">([0-9,]+)円', block)
        total = re.search(r"税込([0-9,]+)円", block)
        stock = re.search(r'<dl class="__stock">\s*<dt>在庫</dt>\s*<dd>([^<]+)</dd>', block)
        if price:
            row["price"] = price[1].replace(",", "")
        if total:
            row["priceWithTax"] = total[1].replace(",", "")
        if stock:
            row["stockText"] = stock[1].strip()[:60]
        rows.append(row)
    return rows[:12]


def product(site, row, reader):
    checkpoint()
    try:
        html = reader(row["url"]).decode("utf-8")
        if site == "japan":
            items = variants(html)
            if items:
                row["variants"] = items
                return
        else:
            page = ProductPage()
            page.feed(html)
            page.close()
            if page.sku and page.sku == row["url"].split("it_id=")[-1]:
                row["sku"] = page.sku
                if page.price and float(page.price) > 0:
                    row["price"] = page.price
                    row["currency"] = "KRW" if site == "korea" else page.currency
                if page.orderable:
                    row["saleStatus"] = "order button shown"
                return
    except (httpx.HTTPError, OSError, ValueError):
        pass
    row["detailError"] = "Could not verify product details"


def shop_details(site, body, rows, reader, detail):
    if not rows:
        return
    if site == "america":
        products = json.loads(body)["resources"]["results"]["products"]
        by_path = {urlsplit(row["url"]).path: row for row in rows}
        for item in products:
            if not isinstance(item.get("url"), str):
                continue
            url = urlsplit(item["url"])
            if (
                url.scheme not in ("", "https")
                or url.netloc not in ("", "robotis.us")
                or url.path not in by_path
            ):
                continue
            row = by_path[url.path]
            if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", str(item.get("price"))):
                row.update(price=str(item["price"]), currency="USD")
            if isinstance(item.get("available"), bool):
                row["saleStatus"] = "available" if item["available"] else "unavailable"
        return
    if detail == "full":
        with ThreadPoolExecutor(max_workers=MAX_PRODUCTS) as pool:
            tasks = [
                pool.submit(copy_context().run, product, site, row, reader)
                for row in rows[:MAX_PRODUCTS]
            ]
            for task in tasks:
                task.result()
            checkpoint()
        for row in rows[MAX_PRODUCTS:]:
            row["detailSkipped"] = "Limit of three product pages per shop"
