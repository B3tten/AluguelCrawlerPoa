from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import scrapy

from rent_crawler.source_utils import canonical_property, find_ld
from rent_crawler.spiders.base import SourceSpider


def with_page(url, page):
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query))
    query['page'] = page
    return urlunsplit(parts._replace(query=urlencode(query)))


class AuxiliadoraSpider(SourceSpider):
    name = 'auxiliadora'
    source = 'auxiliadora'
    custom_settings = {
        'CONCURRENT_REQUESTS_PER_DOMAIN': 1,
        'DOWNLOAD_DELAY': 1,
    }

    def build_requests(self, payload):
        start_urls = payload.get('start_urls') or []
        total_pages = int(payload.get('max_pages') or 5)

        for url in start_urls:
            for page in range(1, total_pages + 1):
                yield scrapy.Request(
                    with_page(url, page),
                    callback=self.parse,
                    cb_kwargs={'page': page},
                    dont_filter=True,
                )

    def parse(self, response, page):
        listings = find_ld(response, 'RealEstateListing')
        if not listings:
            self.logger.info('Auxiliadora page %s has no listings', page)
            return

        for entry in listings:
            identifier = entry.get('identifier')
            if not identifier:
                continue

            offers = entry.get('offers') or [{}]
            offer = offers[0] if isinstance(offers, list) else offers
            item = offer.get('itemOffered') or {}
            address = item.get('address') or {}
            geo = item.get('geo') or {}
            floor_size = item.get('floorSize') or {}

            name_parts = [part.strip() for part in (entry.get('name') or '').split(' - ')]
            property_type = name_parts[0] if name_parts else None
            neighbourhood = name_parts[1] if len(name_parts) > 1 else None
            city = name_parts[2] if len(name_parts) > 2 else 'Porto Alegre'

            parking = None
            for amenity in item.get('amenityFeature') or []:
                if 'vaga' in (amenity.get('name') or '').lower():
                    parking = amenity.get('value')
                    break

            image = entry.get('image')
            if isinstance(image, dict):
                image = image.get('url') or image.get('contentUrl')
            if isinstance(image, list):
                images = image
            else:
                images = [image] if image else []

            yield canonical_property(
                code=f'aux-{identifier}',
                url=entry.get('url'),
                street=address.get('streetAddress'),
                neighbourhood=neighbourhood,
                city=city,
                state='RS',
                lat=geo.get('latitude'),
                lng=geo.get('longitude'),
                property_type=property_type,
                area=floor_size.get('value'),
                bedrooms=item.get('numberOfBedrooms'),
                bathrooms=item.get('numberOfBathroomsTotal'),
                parking=parking,
                rent=offer.get('price'),
                total=offer.get('price'),
                images=images,
            )
