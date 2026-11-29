from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import scrapy

from rent_crawler.source_utils import canonical_property, next_data
from rent_crawler.spiders.base import SourceSpider

TYPE_LABELS = {
    'default': 'Apartamento',
    'rooftop': 'Cobertura',
    'studio': 'Studio',
    'duplex': 'Duplex',
    'triplex': 'Triplex',
    'garden': 'Garden',
    'conjugate': 'Conjugado',
    'house': 'Casa',
}


def with_page(url, page):
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query))
    query['pagina'] = page
    return urlunsplit(parts._replace(query=urlencode(query)))


class LoftSpider(SourceSpider):
    name = 'loft'
    source = 'loft'
    custom_settings = {
        'CONCURRENT_REQUESTS_PER_DOMAIN': 1,
        'DOWNLOAD_DELAY': 1,
    }

    def build_requests(self, payload):
        start_urls = payload.get('start_urls') or []
        total_pages = int(payload.get('max_pages') or 4)

        for url in start_urls:
            for page in range(1, total_pages + 1):
                yield scrapy.Request(
                    with_page(url, page),
                    callback=self.parse,
                    cb_kwargs={'page': page},
                    dont_filter=True,
                )

    def parse(self, response, page):
        data = next_data(response)
        queries = (
            data.get('props', {})
            .get('pageProps', {})
            .get('dehydratedState', {})
            .get('queries', [])
        )
        results = []
        for query in queries:
            listings = (query.get('state', {}).get('data', {}) or {}).get('listings')
            if listings:
                results = listings
                break

        if not results:
            self.logger.info('Loft page %s has no listings', page)
            return

        for entry in results:
            listing = entry.get('listing') or {}
            venda = getattr(self, 'negocio', 'aluguel') == 'venda'
            tipos = ('FOR_SALE', 'FOR_SALE_OR_RENT') if venda else ('FOR_RENT', 'FOR_SALE_OR_RENT')
            if listing.get('transactionType') not in tipos:
                continue
            listing_id = listing.get('id')
            if not listing_id:
                continue

            address = listing.get('address') or {}
            geo = listing.get('_geoloc') or {}
            condo = listing.get('complexFee')
            iptu = listing.get('propertyTax')
            if venda:
                rent = listing.get('salePrice') or listing.get('price')
                total = rent
            else:
                rent = listing.get('rentalPrice')
                expenses = listing.get('monthlyExpenses') or 0
                total = (rent or 0) + expenses if rent else None

            photos = [
                f'https://content.loft.com.br/homes/{listing_id}/desktop_{photo}'
                for photo in listing.get('photos') or []
                if photo and not photo.startswith('http')
            ]

            yield canonical_property(
                code=f'loft-{listing_id}',
                url=f'https://loft.com.br/imovel/{listing_id}',
                street=address.get('streetName'),
                street_number=address.get('number'),
                neighbourhood=address.get('neighborhood'),
                city=address.get('city') or 'Porto Alegre',
                state=address.get('state') or 'RS',
                lat=geo.get('lat') or address.get('lat'),
                lng=geo.get('lng') or address.get('lng'),
                property_type=TYPE_LABELS.get(
                    listing.get('propertyType'), listing.get('propertyType')
                ),
                area=listing.get('area'),
                bedrooms=listing.get('bedrooms'),
                bathrooms=listing.get('restrooms'),
                suites=listing.get('suits'),
                parking=listing.get('parkingSpots'),
                rent=rent,
                condo=condo,
                iptu=iptu,
                total=total,
                description=listing.get('description'),
                features=(listing.get('amenities') or [])
                + (listing.get('condominiumLeisure') or [])
                + (listing.get('unitFeatures') or []),
                images=photos,
            )
