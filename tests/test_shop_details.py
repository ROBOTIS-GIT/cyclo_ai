import json

from cyclo_ai.shop_details import shop_details


def test_item_form_and_limits():
    rows = [{"url": f"https://shop-kr.robotis.com/shop/item.php?it_id={n}"} for n in range(4)]
    form = b'<input name="it_id[]" value="0"><input id="it_price" value="12500"><input id="sit_btn_buy">'
    shop_details("korea", b"", rows, lambda url: form, "full")
    assert rows[0]["price"] == "12500" and rows[0]["currency"] == "KRW"
    assert rows[0]["saleStatus"] == "order button shown"
    assert rows[1]["detailError"] and "price" not in rows[1]
    assert rows[3]["detailSkipped"]
    row = {"url": "https://shop-global.robotis.com/shop/item.php?it_id=0"}
    shop_details(
        "international",
        b"",
        [row],
        lambda url: form + b'<input id="current_currency" value="usd">',
        "full",
    )
    assert row["currency"] == "USD"


def test_japan_keeps_variant_prices_separate():
    row = {"url": "https://e-shop.robotis.co.jp/product.php?id=44"}
    body = """<tr class="__item __item--1"><h2 class="__name">R</h2>
    <span class="c-tax-price __tax-price">1,200円</span>(税込1,320円)
    <dl class="__stock"><dt>在庫</dt><dd>5</dd></dl></tr>
    <tr class="__item __item--2"><h2 class="__name">T</h2>
    <dl class="__stock"><dt>在庫</dt><dd>在庫切れ</dd></dl></tr>""".encode()
    shop_details("japan", b"", [row], lambda url: body, "full")
    r, t = row["variants"]
    assert r["price"] == "1200" and r["priceWithTax"] == "1320"
    assert "price" not in t and t["stockText"] == "在庫切れ"


def test_america_listing():
    row = {"url": "https://robotis.us/products/kit"}
    products = [
        {"url": "/products/kit?q=search", "price": "3.50", "available": False},
        {"url": "https://other.invalid/products/kit", "price": "1"},
    ]
    body = json.dumps({"resources": {"results": {"products": products}}}).encode()
    shop_details("america", body, [row], None, "compact")
    assert (row["price"], row["currency"], row["saleStatus"]) == ("3.50", "USD", "unavailable")
