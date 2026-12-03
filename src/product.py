"""Product-page structured data extraction for Tech Shot evergreen reels.

Uses extruct to read JSON-LD/microdata/OpenGraph embedded in a product page
and price-parser to normalise the price.  This is a research helper: prices
must still be verified against a second source before publishing.
"""

import requests


def _walk(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk(child)


def _price_value(raw):
    if raw is None:
        return None, None
    try:
        from price_parser import Price
        parsed = Price.fromstring(str(raw))
        if parsed.amount is not None:
            return float(parsed.amount), parsed.currency
    except Exception:
        pass
    try:
        return float(str(raw).replace(",", "")), None
    except ValueError:
        return None, None


def extract_product(html, url=""):
    """Extract name/brand/price/currency/image from product-page HTML."""
    import extruct
    data = extruct.extract(
        html,
        base_url=url or None,
        syntaxes=["json-ld", "microdata", "opengraph"],
        uniform=True,
    )
    nodes = []
    for values in data.values():
        nodes.extend(_walk(values))
    product = next(
        (n for n in nodes if str(n.get("@type", "")).lower() == "product"),
        {},
    )
    offers = product.get("offers") or {}
    if isinstance(offers, list):
        offers = offers[0] if offers else {}
    raw_price = offers.get("price") or offers.get("lowPrice") or product.get("price")
    amount, symbol = _price_value(raw_price)
    brand = product.get("brand") or ""
    if isinstance(brand, dict):
        brand = brand.get("name", "")
    image = product.get("image") or ""
    if isinstance(image, list):
        image = image[0] if image else ""
    if isinstance(image, dict):
        image = image.get("url", "")
    return {
        "name": product.get("name", ""),
        "brand": brand,
        "price": amount,
        "currency": offers.get("priceCurrency") or symbol or "",
        "image": image,
        "url": url,
        "source": "structured-data" if product else "none",
    }


def fetch_product(url, timeout=20):
    resp = requests.get(
        url,
        timeout=timeout,
        headers={"User-Agent": "TechShot research (price verification)"},
    )
    resp.raise_for_status()
    return extract_product(resp.text, url=url)
