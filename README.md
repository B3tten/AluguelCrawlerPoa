# RentCrawler

Crawlers para sites de aluguel com persistência em banco de dados não relacional e deduplicação de itens usando banco em memória. 

O projeto visa agregar as informações disponíveis em sites de aluguel em um único local para facilitar a busca de um novo apartamento e ter mais parâmetros de busca além dos que os sites disponibilizam.

## Sites de aluguel

- [VivaReal](https://vivareal.com.br/)
- [ZAP Imóveis](https://www.zapimoveis.com.br/)
- [QuintoAndar](https://www.quintoandar.com.br/)

## Requisitos

- Python 3.8+
- Poetry
- MongoDB
- Redis

## Execução

Os crawlers usam o Redis para fazer o controle da extração, então é necessário configurar o acesso ao banco antes de executar.
As informações necessárias para realizar a requisição para cada site estão mapeadas em JSON na pasta `data`.
Esse mapeamento é utilizado na extração dos dados de cada site e pode ser atualizado conforme a necessidade, de acordo com o seguinte formato:

```json
{
  "data": {
    "method": "",
    "url": "",
    "headers": {
    },
    "body": ""
  },
  "params": {
    "page_start": 1,
    "total_pages": 10,
    "page_size": 10
  }
}
```

Os valores no campo `data` serão repassados para um [`scrapy.Request`](https://docs.scrapy.org/en/latest/topics/request-response.html#request-objects), então é possível adicionar qualquer parâmetro que a classe aceita via esse arquivo JSON.
O campo `params` define os seguintes parâmetros de paginação:

- **`page_start`**
  - Número da página que a extração do crawler deve partir.
- **`total_pages`**
  - Quantidade máxima de páginas processadas pelo crawler.
- **`page_size`**
  - Número de propriedades que será retornado na requisição. 

Os crawlers usam as urls internas de cada site para extrair os dados ao invés de acessar a página de busca. 
Atualmente as urls estão apontando para a cidade de **Porto Alegre (RS)**, para atualizar o local é preciso descobrir essa url interna ou o payload de dados enviado na requisição de cada site para a cidade desejada e atualizar o arquivo com os dados de requisição na pasta `data` com os valores desejados. 

Mais informações em:
- https://docs.scrapy.org/en/latest/topics/developer-tools.html#the-network-tool
- https://docs.scrapy.org/en/latest/topics/dynamic-content.html

## Docker

Para subir uma instância local do Redis/MongoDB e salvar o resultado do crawler, configure os parâmetros necessários via arquivo `.env`:

```sh
MONGO_INITDB_DATABASE: rent
MONGO_INITDB_ROOT_USERNAME: root
MONGO_INITDB_ROOT_PASSWORD: pass

ME_CONFIG_MONGODB_SERVER: mongodb
ME_CONFIG_MONGODB_ADMINUSERNAME: root
ME_CONFIG_MONGODB_ADMINPASSWORD: pass

REDIS_PASSWORD: root
```

Depois execute:

```sh
docker-compose up -d
```

Após essa configuração os seguintes endpoints estarão disponíveis:

- MongoDB: `mongodb://root:pass@localhost:27017`
- Redis:  `redis://root@localhost:9001/0`
- Mongo Express: `http://localhost:8082`

## Rodar

```
python run_spider vr
```

### Dependências

```
poetry install --with=dev
```

## Dashboard local (Porto Alegre)

O projeto inclui um dashboard web em Flask (`dashboard/`) com mapa interativo (Leaflet + clusters), filtros por portal, quartos e preço, além de um botão **Buscar atualizações** que executa os crawlers em tempo real.

```sh
pip install -r dashboard/requirements.txt
python dashboard/app.py
```

Acesse http://127.0.0.1:8000. O dashboard lê os imóveis do MongoDB e usa o Redis para o controle de deduplicação dos crawlers.

Variáveis de ambiente opcionais:

| Variável | Padrão |
| --- | --- |
| `MONGODB_URI` | `mongodb://root:pass@localhost:27017` |
| `MONGODB_DATABASE` | `rent` |
| `REDIS_HOST` / `REDIS_PORT` | `localhost` / `6379` |
| `CRAWLER_CITY` | `Porto Alegre` |
| `CRAWLER_LAT` / `CRAWLER_LNG` | `-30.0346` / `-51.2177` |
| `FLASK_DEBUG` | desligado |

**Observação:** no momento apenas ZAP Imóveis e QuintoAndar estão ativos; o endpoint do VivaReal deixou de responder.

### Filtro por trajeto de ônibus

O dashboard inclui um filtro **Trajeto de ônibus** para o ponto **Av. Cristóvão Colombo, 1249**. Ele lista as 9 linhas que param nesse ponto (6102, 617, 620, 6372, 671, 6712, T5, T51 e T52), desenha os trajetos no mapa e permite mostrar apenas imóveis a até **100, 200, 300 ou 500 m** do trajeto das linhas selecionadas.

Os dados de linhas e itinerários vêm do **GTFS da EPTC** (Dados Abertos POA) e ficam em `data/bus_routes.json`. Para regenerar:

```sh
python build_bus_routes.py
```

O script baixa o GTFS (ou usa `--gtfs caminho.zip`), encontra as paradas próximas ao ponto, extrai os trajetos das linhas que passam ali e simplifica as geometrias.

# License

Distributed under the GNU License. See LICENSE for more information.
