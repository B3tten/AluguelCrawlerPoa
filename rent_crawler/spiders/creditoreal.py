import time
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import requests
import scrapy
from scrapy.http import HtmlResponse

from rent_crawler.source_utils import canonical_property, next_data, slugify
from rent_crawler.spiders.base import SourceSpider

USER_AGENT = (
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
    '(KHTML, like Gecko) Chrome/124.0 Safari/537.36'
)


def with_page(url, page):
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query))
    query['page'] = page
    return urlunsplit(parts._replace(query=urlencode(query)))


class CreditoRealSpider(SourceSpider):
    name = 'creditoreal'
    source = 'creditoreal'
    custom_settings = {
        'CONCURRENT_REQUESTS_PER_DOMAIN': 1,
        'DOWNLOAD_DELAY': 1,
    }

    def build_requests(self, payload):
        start_urls = payload.get('start_urls') or []
        total_pages = int(payload.get('max_pages') or 5)

        session = requests.Session()
        session.headers.update({
            'User-Agent': USER_AGENT,
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'pt-BR,pt;q=0.9',
        })

        self._pages = {}
        for url in start_urls:
            for page in range(1, total_pages + 1):
                page_url = with_page(url, page)
                html = self._fetch(session, page_url)
                if not html:
                    self.logger.warning('Crédito Real page %s could not be fetched', page)
                    continue

                token = f'{page}-{len(self._pages)}'
                self._pages[token] = (page_url, html)
                yield scrapy.Request(
                    f'data:text/html;charset=utf-8,{token}',
                    callback=self.parse_fetched,
                    cb_kwargs={'token': token, 'page': page},
                    dont_filter=True,
                )

    def _fetch(self, session, url):
        for attempt in range(4):
            try:
                response = session.get(url, timeout=45)
                if response.status_code == 200:
                    return response.text
                if response.status_code not in (429, 500, 502, 503, 504):
                    response.raise_for_status()
            except requests.RequestException as exc:
                self.logger.warning('Crédito Real request failed: %s', exc)

            time.sleep(4 * (attempt + 1))
        return ''

    def parse_fetched(self, response, token, page):
        url, html = self._pages.pop(token)
        page_response = HtmlResponse(
            url=url,
            body=html.encode('utf-8'),
            encoding='utf-8',
            request=response.request,
        )
        yield from self.parse(page_response, page)

    def parse(self, response, page):
        data = next_data(response)
        page_props = data.get('props', {}).get('pageProps', {}) or {}
        rentals = (
            page_props.get('rentals')
            or page_props.get('sales')
            or page_props.get('properties')
            or {}
        )
        results = rentals.get('results') or []
        if not results:
            self.logger.info('Crédito Real page %s has no results', page)
            return

        geolocations = {}
        for marker in rentals.get('markers') or []:
            code = (marker.get('info') or {}).get('code')
            if code:
                geolocations[code] = marker.get('geolocation') or {}

        for result in results:
            code = result.get('code')
            if not code:
                continue

            address = result.get('address') or {}
            details = result.get('characteristics') or {}
            geo = geolocations.get(code) or {}
            neighbourhood = address.get('neighborhood')

            caminho = 'vendas' if getattr(self, 'negocio', 'aluguel') == 'venda' else 'alugueis'
            detail_url = (
                'https://www.creditoreal.com.br/' + caminho + '/imovel/'
                '{type}-em-{neighbourhood}-porto-alegre-cod-{code}'
            ).format(
                type=slugify(result.get('type') or 'imovel'),
                neighbourhood=slugify(neighbourhood or 'porto-alegre'),
                code=code.lower(),
            )

            yield canonical_property(
                code=f'cr-{code}',
                url=detail_url,
                street=address.get('street'),
                neighbourhood=neighbourhood,
                city=address.get('city') or 'Porto Alegre',
                state=address.get('state') or 'RS',
                lat=geo.get('lat'),
                lng=geo.get('lng'),
                property_type=result.get('type'),
                area=details.get('area'),
                bedrooms=details.get('rooms'),
                suites=details.get('suites'),
                parking=details.get('parking'),
                rent=result.get('price'),
                total=result.get('totalValue'),
                features=result.get('tags') or [],
                images=[
                    image.get('url')
                    for image in result.get('images') or []
                    if isinstance(image, dict)
                ],
            )
