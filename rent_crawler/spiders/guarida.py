import json

import scrapy
from urllib.parse import urljoin

from rent_crawler.source_utils import canonical_property, split_street
from rent_crawler.spiders.base import SourceSpider


class GuaridaSpider(SourceSpider):
    name = 'guarida'
    source = 'guarida'
    custom_settings = {
        'CONCURRENT_REQUESTS_PER_DOMAIN': 1,
        'DOWNLOAD_DELAY': 1,
    }

    def build_requests(self, payload):
        api = payload['api']
        total_pages = int(payload.get('max_pages') or 5)

        for page in range(1, total_pages + 1):
            body = dict(api['body'])
            body['pagina'] = str(page)
            yield scrapy.Request(
                api['url'],
                method='POST',
                body=json.dumps(body),
                headers={
                    'Content-Type': 'application/json',
                    'Accept': '*/*',
                    'Origin': 'https://guarida.com.br',
                    'Referer': api.get(
                        'referer',
                        'https://guarida.com.br/busca/alugar/residencial+comercial/porto-alegre-rs',
                    ),
                },
                callback=self.parse,
                cb_kwargs={'page': page},
                dont_filter=True,
            )

    def parse(self, response, page):
        try:
            data = json.loads(response.text)
        except ValueError:
            self.logger.warning('Guarida page %s returned no JSON', page)
            return

        for imovel in data.get('imoveis') or []:
            code = imovel.get('codigo')
            if not code:
                continue

            properties = {
                prop.get('slug'): prop.get('valor')
                for prop in imovel.get('propriedades') or []
            }
            prices = imovel.get('valores') or {}
            street, street_number = split_street(imovel.get('logradouro'))
            address_parts = [part.strip() for part in (imovel.get('endereco') or '').split(',')]
            neighbourhood = address_parts[0] if address_parts else None
            city = 'Porto Alegre'
            if len(address_parts) > 1:
                city = address_parts[1].split('-')[0].strip() or city

            yield canonical_property(
                code=f'gar-{code}',
                url=urljoin('https://guarida.com.br', imovel.get('url') or ''),
                street=street,
                street_number=street_number,
                neighbourhood=neighbourhood,
                city=city,
                lat=imovel.get('latitude'),
                lng=imovel.get('longitude'),
                property_type=(imovel.get('tipo') or {}).get('nome'),
                area=properties.get('area'),
                bedrooms=properties.get('dormitorios'),
                bathrooms=properties.get('banheiro'),
                suites=properties.get('suite'),
                parking=properties.get('vaga'),
                rent=prices.get('valor'),
                condo=prices.get('condominio'),
                iptu=prices.get('iptu'),
                total=prices.get('total'),
                title=imovel.get('titulo'),
                features=(imovel.get('caracteristicas') or {}).get('imovel'),
                images=[photo.get('url') for photo in imovel.get('fotos') or []],
            )
