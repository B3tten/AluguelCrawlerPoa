"""Shared helpers for the HTML/JSON listing spiders.

The spiders in this package all emit a canonical document so the dashboard can
normalise every portal the same way::

    {
        "code": "guarida-123",
        "url": "https://...",
        "address": {"street", "street_number", "neighbourhood", "city", "state",
                    "lat", "lng"},
        "prices": {"rent", "condominium", "iptu", "total"},
        "details": {"type", "area", "bedrooms", "bathrooms", "suites", "parking"},
        "text_details": {"title", "description", "features"},
        "media": {"images"},
    }
"""

from __future__ import annotations

import json
import re

CITY = "Porto Alegre"
STATE = "RS"


def clean(value):
    if value is None:
        return None
    value = re.sub(r"\s+", " ", str(value)).strip()
    return value or None


def money(value):
    """Parse ``R$ 2.500`` / ``2.500,00`` / ``92.15`` into a float."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)

    cleaned = re.sub(r"[^\d,.]", "", str(value))
    if not cleaned:
        return None
    if "," in cleaned:
        cleaned = cleaned.replace(".", "").replace(",", ".")
    elif cleaned.count(".") > 1 or (
        cleaned.count(".") == 1 and len(cleaned.rsplit(".", 1)[1]) == 3
    ):
        cleaned = cleaned.replace(".", "")
    try:
        return float(cleaned)
    except ValueError:
        return None


def number(value):
    parsed = money(value)
    if parsed is None:
        return None
    return int(parsed) if parsed.is_integer() else parsed


def coord(value):
    """Parse a latitude/longitude keeping its sign."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)

    cleaned = re.sub(r"[^0-9,.\-]", "", str(value)).replace(",", ".")
    try:
        return float(cleaned)
    except ValueError:
        return None


def split_street(value):
    """Split ``Avenida Ganzo, 649`` into street + number."""
    value = clean(value)
    if not value:
        return None, None
    match = re.match(r"^(.*?),\s*(\d+[A-Za-z]?)\s*$", value)
    if match:
        return match.group(1).strip(), match.group(2)
    return value, None


def slugify(value):
    value = clean(value) or ""
    value = value.lower()
    value = re.sub(r"[áàâãä]", "a", value)
    value = re.sub(r"[éèêë]", "e", value)
    value = re.sub(r"[íìîï]", "i", value)
    value = re.sub(r"[óòôõö]", "o", value)
    value = re.sub(r"[úùûü]", "u", value)
    value = re.sub(r"[ç]", "c", value)
    value = re.sub(r"[^a-z0-9]+", "-", value)
    return value.strip("-")


def canonical_property(
    *,
    code,
    url=None,
    street=None,
    street_number=None,
    neighbourhood=None,
    city=CITY,
    state=STATE,
    lat=None,
    lng=None,
    property_type=None,
    area=None,
    bedrooms=None,
    bathrooms=None,
    suites=None,
    parking=None,
    rent=None,
    condo=None,
    iptu=None,
    total=None,
    title=None,
    description=None,
    features=None,
    images=None,
):
    total = money(total)
    if total is None:
        total = sum(v for v in (money(rent), money(condo), money(iptu)) if v)

    return {
        "code": str(code),
        "url": url,
        "address": {
            "street": clean(street),
            "street_number": clean(street_number),
            "neighbourhood": clean(neighbourhood),
            "city": clean(city),
            "state": clean(state),
            "lat": coord(lat),
            "lng": coord(lng),
        },
        "prices": {
            "rent": money(rent),
            "condominium": money(condo),
            "iptu": money(iptu),
            "total": total or None,
        },
        "details": {
            "type": clean(property_type),
            "area": number(area),
            "bedrooms": number(bedrooms),
            "bathrooms": number(bathrooms),
            "suites": number(suites),
            "parking": number(parking),
        },
        "text_details": {
            "title": clean(title),
            "description": clean(description),
            "features": [clean(feature) for feature in (features or []) if clean(feature)],
        },
        "media": {
            "images": [img for img in (images or []) if isinstance(img, str) and img.startswith("http")],
        },
    }


def ld_json(response):
    """Return every JSON-LD document embedded in a response."""
    documents = []
    for raw in response.css('script[type="application/ld+json"]::text').getall():
        try:
            documents.append(json.loads(raw))
        except (TypeError, ValueError):
            continue
    return documents


def find_ld(response, wanted):
    """Find JSON-LD entries of a type, flattening ``@graph`` documents."""
    found = []
    seen = set()

    def key(document):
        return (
            document.get('@id')
            or document.get('identifier')
            or document.get('url')
            or json.dumps(document, sort_keys=True, default=str)
        )

    def visit(document):
        if isinstance(document, list):
            for item in document:
                visit(item)
        elif isinstance(document, dict):
            if document.get('@type') == wanted:
                marker = key(document)
                if marker not in seen:
                    seen.add(marker)
                    found.append(document)
            for value in document.values():
                if isinstance(value, (dict, list)):
                    visit(value)

    for document in ld_json(response):
        visit(document)
    return found


def next_data(response):
    raw = response.css("script#__NEXT_DATA__::text").get()
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except ValueError:
        return {}
