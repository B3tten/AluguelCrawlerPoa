import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import scrapy

from rent_crawler.source_utils import (
    canonical_property,
    find_ld,
    split_street,
)
from rent_crawler.spiders.base import SourceSpider

PRICE_RE = re.compile(r'R\$\s*([\d.]+)')
AREA_RE = re.compile(r'([\d.,]+)\s*m²')
BEDROOMS_RE = re.compile(r'(\d+)\s*quarto', re.IGNORECASE)
SUITES_RE = re.compile(r'(\d+)\s*su[ií]te', re.IGNORECASE)
PARKING_RE = re.compile(r'(\d+)\s*vaga', re.IGNORECASE)
GEO_RE = re.compile(
    r'"address":"([^"]+)","city":"([^"]+)","state":"([^"]+)",'
    r'"neighborhood":"([^"]+)","lat":"?(-?[\d.]+)"?,"lng":"?(-?[\d.]+)"?'
)
TYPE_RE = re.compile(r'^(.*?)(?:\s+(?:no|em|com)\s+|,)')
CODE_RE = re.compile(r'-(\d+)-lu/?$')


def with_page(url, page):
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query))
    query['pagina'] = page
    return urlunsplit(parts._replace(query=urlencode(query)))


class LuaggeSpider(SourceSpider):
    name = 'luagge'
    source = 'luagge'
    custom_settings = {
        'CONCURRENT_REQUESTS_PER_DOMAIN': 2,
        'DOWNLOAD_DELAY': 0.5,
    }

    def build_requests(self, payload):
        start_urls = payload.get('start_urls') or []
        total_pages = int(payload.get('max_pages') or 4)

        for url in start_urls:
            for page in range(1, total_pages + 1):
                yield scrapy.Request(
                    with_page(url, page),
                    callback=self.parse_list,
                    cb_kwargs={'page': page},
                    dont_filter=True,
                )

    def parse_list(self, response, page):
        urls = []
        for listing in find_ld(response, 'ItemList'):
            for element in listing.get('itemListElement') or []:
                url = element.get('url') if isinstance(element, dict) else None
                if url and url not in urls:
                    urls.append(url)

        if not urls:
            self.logger.info('Luagge page %s has no listings', page)
            return

        for url in urls:
            yield scrapy.Request(url, callback=self.parse_detail, dont_filter=True)

    def parse_detail(self, response):
        entry = (find_ld(response, 'RealEstateListing') or [{}])[0]
        name = entry.get('name') or ''
        description = entry.get('description') or ''

        meta_description = response.css('meta[property="og:description"]::attr(content)').get() or ''
        price = PRICE_RE.search(meta_description) or PRICE_RE.search(response.text)
        area = AREA_RE.search(meta_description)
        bedrooms = BEDROOMS_RE.search(meta_description)
        suites = SUITES_RE.search(meta_description)
        parking = PARKING_RE.search(meta_description)

        # The Next.js flight payload carries the listing coordinates in a small
        # object next to the address; unescape it so a plain regex works.
        address_match = GEO_RE.search(response.text.replace('\\"', '"'))
        street, street_number = split_street(address_match.group(1) if address_match else None)
        neighbourhood = address_match.group(4) if address_match else None
        city = address_match.group(2) if address_match else 'Porto Alegre'
        if not address_match:
            city_match = re.search(r'([A-Z][\w\s]+) - ([A-Z][a-z]+)$', name)
            if city_match:
                neighbourhood = city_match.group(1)
                city = city_match.group(2)

        type_match = TYPE_RE.match(name)
        property_type = type_match.group(1).strip() if type_match else None

        images = entry.get('image') or []
        if isinstance(images, str):
            images = [images]

        code_match = CODE_RE.search(response.url)
        code = code_match.group(1) if code_match else response.url.rstrip('/').rsplit('/', 1)[-1]

        yield canonical_property(
            code=f'luagge-{code}',
            url=entry.get('url') or response.url,
            street=street,
            street_number=street_number,
            neighbourhood=neighbourhood,
            city=city,
            state='RS',
            lat=address_match.group(5) if address_match else None,
            lng=address_match.group(6) if address_match else None,
            property_type=property_type,
            area=area.group(1) if area else None,
            bedrooms=bedrooms.group(1) if bedrooms else None,
            suites=suites.group(1) if suites else None,
            parking=parking.group(1) if parking else None,
            rent=price.group(1) if price else None,
            total=price.group(1) if price else None,
            title=name,
            description=description,
            images=images,
        )
