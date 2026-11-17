import re
import time
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import requests
import scrapy
from scrapy.http import HtmlResponse

from rent_crawler.source_utils import canonical_property, find_ld
from rent_crawler.spiders.base import SourceSpider

GEO_RE = re.compile(r'q=(-?\d+\.\d+)%2C(-?\d+\.\d+)')
PARKING_RE = re.compile(r'(\d+)\s*vaga', re.IGNORECASE)
SUITES_RE = re.compile(r'(\d+)\s*su[ií]te', re.IGNORECASE)
NEIGHBOURHOOD_RE = re.compile(r'em\s+(.+?),\s*Porto Alegre', re.IGNORECASE)

USER_AGENT = (
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
    '(KHTML, like Gecko) Chrome/124.0 Safari/537.36'
)

TYPE_LABELS = {
    'Apartment': 'Apartamento',
    'House': 'Casa',
    'SingleFamilyResidence': 'Casa',
    'Condominium': 'Condomínio',
    'Studio': 'Studio',
}


def with_page(url, page):
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query))
    query['page'] = page
    return urlunsplit(parts._replace(query=urlencode(query)))


class VivaRealSpider(SourceSpider):
    name = 'viva_real'
    source = 'viva_real'
    custom_settings = {
        'CONCURRENT_REQUESTS_PER_DOMAIN': 1,
        'DOWNLOAD_DELAY': 1,
    }

    def build_requests(self, payload):
        start_urls = payload.get('start_urls') or []
        total_pages = int(payload.get('max_pages') or 3)
        detail_limit = int(payload.get('detail_limit') or 0)

        session = requests.Session()
        session.headers.update({
            'User-Agent': USER_AGENT,
            'Accept': '*/*',
            'Accept-Language': 'pt-BR,pt;q=0.9',
            'Referer': 'https://www.vivareal.com.br/',
        })

        self._items = []
        seen = set()
        products = []
        for url in start_urls:
            for page in range(1, total_pages + 1):
                html = self._fetch(session, with_page(url, page))
                if not html:
                    self.logger.warning('VivaReal page %s could not be fetched', page)
                    continue

                page_response = HtmlResponse(
                    url=url, body=html.encode('utf-8'), encoding='utf-8'
                )
                for product in self._products(page_response):
                    identifier = product.get('@id')
                    if not identifier or identifier in seen:
                        continue
                    seen.add(identifier)
                    products.append(product)

        detail_budget = detail_limit or len(products)
        for index, product in enumerate(products):
            coords = None
            if index < detail_budget:
                detail_html = self._fetch(session, product['url'])
                coords = GEO_RE.search(detail_html) if detail_html else None
                time.sleep(0.3)
            self._items.append(self._build_item(product, coords))

        if self._items:
            yield scrapy.Request(
                'data:text/html;charset=utf-8,ok',
                callback=self.emit_items,
                dont_filter=True,
            )

    def _fetch(self, session, url):
        for attempt in range(4):
            try:
                response = session.get(url, timeout=45)
                if response.status_code == 200:
                    return response.text
                if response.status_code not in (403, 429, 500, 502, 503, 504):
                    return ''
            except requests.RequestException as exc:
                self.logger.warning('VivaReal request failed: %s', exc)

            time.sleep(3 * (attempt + 1))
        return ''

    @staticmethod
    def _products(response):
        products = []
        for listing in find_ld(response, 'ItemList'):
            for element in listing.get('itemListElement') or []:
                product = (element or {}).get('item') or {}
                if product.get('@id') and product.get('url'):
                    products.append(product)
        return products

    def _build_item(self, product, coords):
        offer = product.get('offers') or {}
        if isinstance(offer, list):
            offer = offer[0] if offer else {}

        address = product.get('address') or {}
        floor_size = product.get('floorSize') or {}
        additional_type = str(product.get('additionalType') or '').rsplit('/', 1)[-1]
        name = product.get('name') or ''

        images = product.get('image') or []
        if isinstance(images, str):
            images = [images]

        parking = PARKING_RE.search(name)
        suites = SUITES_RE.search(name)
        neighbourhood = NEIGHBOURHOOD_RE.search(name)

        return canonical_property(
            code=f"vr-{product['@id']}",
            url=product['url'],
            street=address.get('streetAddress'),
            neighbourhood=neighbourhood.group(1).strip() if neighbourhood else None,
            city=address.get('addressLocality') or 'Porto Alegre',
            state=address.get('addressRegion') or 'RS',
            lat=coords.group(1) if coords else None,
            lng=coords.group(2) if coords else None,
            property_type=TYPE_LABELS.get(additional_type, additional_type or None),
            area=floor_size.get('value'),
            bedrooms=product.get('numberOfBedrooms'),
            bathrooms=product.get('numberOfBathroomsTotal'),
            suites=suites.group(1) if suites else None,
            parking=parking.group(1) if parking else None,
            rent=offer.get('price'),
            total=offer.get('price'),
            title=name,
            description=product.get('description'),
            features=[
                feature.get('name')
                for feature in product.get('amenityFeature') or []
                if isinstance(feature, dict) and feature.get('name')
            ],
            images=images,
        )

    def emit_items(self, response):
        yield from self._items
