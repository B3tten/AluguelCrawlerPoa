import json

from scrapy_redis.spiders import RedisSpider


class SourceSpider(RedisSpider):
    """RedisSpider whose start payload is the portal configuration file.

    The dashboard pushes the contents of ``data/<source>.json`` to
    ``<spider>:start_urls``. Each file contains the entry points (and the
    page cap) used by the spider.
    """

    source = None

    def make_request_from_data(self, data):
        payload = json.loads(data.decode(self.redis_encoding))
        self.payload = payload
        self.negocio = payload.get('negocio') or 'aluguel'
        yield from self.build_requests(payload)

    def build_requests(self, payload):
        raise NotImplementedError()
