import re

import scrapy

from rent_crawler.source_utils import canonical_property, find_ld, split_street
from rent_crawler.spiders.base import SourceSpider

NUMBER_RE = re.compile(r'(\d+)\s*(dorm|su[ií]te|vaga|banh)', re.IGNORECASE)
AREA_RE = re.compile(r'([\d.,]+)\s*m²', re.IGNORECASE)


class BridgeSpider(SourceSpider):
    name = 'bridge'
    source = 'bridge'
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
                    self._url_pagina(url, page),
                    callback=self.parse_list,
                    dont_filter=True,
                )

    def parse_list(self, response):
        urls = []
        for selector in (
            response.css('div.property::attr(data-url)').getall(),
            response.css('a[href*="/imovel/"]::attr(href)').getall(),
        ):
            for url in selector:
                if url and url not in urls:
                    urls.append(url)

        for url in urls:
            yield scrapy.Request(url, callback=self.parse_detail, dont_filter=True)

    def _url_pagina(self, url, page):
        if page <= 1:
            return url
        atualizada = re.sub(
            r'/busca/(alugar|comprar)',
            rf'/busca/pagina-numero/{page}/\1',
            url,
            count=1,
        )
        if atualizada != url:
            return atualizada
        return url.replace('/busca/', f'/busca/pagina-numero/{page}/', 1)

    def parse_detail(self, response):
        html = response.text
        aluguel = re.search(r'Valor do Aluguel</small>\s*R\$\s*([\d.,]+)', html)
        venda = re.search(r'Valor d[ae] Venda</small>\s*R\$\s*([\d.,]+)', html)
        rent = venda if getattr(self, 'negocio', 'aluguel') == 'venda' else aluguel
        if not rent:
            return

        coords = re.search(
            r"const coordinates = \{\s*lat:\s*'([-\d.]+)',\s*lng:\s*'([-\d.]+)'\s*\};",
            html,
        )

        product = (find_ld(response, 'Product') or [{}])[0]
        product_name = product.get('name') or ''
        property_type = product_name.split(',')[0].strip() or None

        address = (response.css('p.address::text').get() or '').strip()
        address_parts = [part.strip() for part in address.split(',') if part.strip()]
        neighbourhood = (response.css('p.neighborhood::text').get() or '').strip() or None
        if not neighbourhood and len(address_parts) > 1:
            neighbourhood = address_parts[1]
        street, street_number = split_street(address_parts[0] if address_parts else None)

        numbers_text = ' '.join(response.css('p.numbers::text').getall())
        area_match = AREA_RE.search(numbers_text) or AREA_RE.search(product_name)
        area = area_match.group(1) if area_match else None

        counts = {}
        for value, label in NUMBER_RE.findall(numbers_text):
            key = label.lower()
            if key.startswith('dorm'):
                counts['bedrooms'] = value
            elif key.startswith('su'):
                counts['suites'] = value
            elif key.startswith('vaga'):
                counts['parking'] = value
            elif key.startswith('banh'):
                counts['bathrooms'] = value

        code_match = re.search(r'/imovel/(\d+)', response.url)
        code = code_match.group(1) if code_match else response.url.rstrip('/').rsplit('/', 1)[-1]
        image = response.css('meta[property="og:image"]::attr(content)').get()
        features = [
            prop.get('name')
            for prop in product.get('additionalProperty') or []
            if isinstance(prop, dict) and prop.get('name')
        ]

        yield canonical_property(
            code=f'bridge-{code}',
            url=response.url,
            street=street,
            street_number=street_number,
            neighbourhood=neighbourhood,
            city='Porto Alegre',
            state='RS',
            lat=coords.group(1) if coords else None,
            lng=coords.group(2) if coords else None,
            property_type=property_type,
            area=area,
            bedrooms=counts.get('bedrooms'),
            bathrooms=counts.get('bathrooms'),
            suites=counts.get('suites'),
            parking=counts.get('parking'),
            rent=rent.group(1),
            total=rent.group(1),
            title=(response.css('h1::text').get() or product_name or '').strip() or None,
            description=product.get('description'),
            features=features,
            images=[image] if image else [],
        )
