import scrapy
from scrapy_playwright.page import PageMethod

from habr_news.items import ProductItem
from habr_news.utils import parse_price, parse_rating


class EcommerceSpider(scrapy.Spider):
    name = 'ecommerce'
    allowed_domains = ['scrapingcourse.com']
    start_urls = ['https://scrapingcourse.com/ecommerce/']

    custom_settings = {
        'ROBOTSTXT_OBEY': False,   
        'DOWNLOAD_HANDLERS': {
            'http': 'scrapy_playwright.handler.ScrapyPlaywrightDownloadHandler',
            'https': 'scrapy_playwright.handler.ScrapyPlaywrightDownloadHandler',
        },
    }

    def __init__(self, category='', stores='', max_pages=22, details='1', *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.category = category or ''
        self.stores = stores.split(',') if stores else []
        self.max_pages = int(max_pages)
        self.details = str(details).lower() not in ('0', 'false', 'no', '')
        if self.category or self.stores:
            self.logger.warning(
                f'--category/--stores ({self.category!r}, {self.stores}) НЕ влияют на выборку: '
                'scrapingcourse.com не поддерживает поиск. Собирается весь каталог.')
        self.logger.info(f'max_pages={self.max_pages}, details={self.details}')

    def closed(self, reason):
        count = self.crawler.stats.get_value('item_scraped_count', 0)
        if count < 100:
            self.logger.warning(f'!!! ВНИМАНИЕ: собрано только {count} items (требуется 100+)')
        else:
            self.logger.info(f'OK: собрано {count} items (требуется 100+)')

    @staticmethod
    def _playwright_meta(selector, **extra):
        meta = {'playwright': True,
                'playwright_page_methods': [PageMethod('wait_for_selector', selector)]}
        meta.update(extra)
        return meta

    def start_requests(self):
        for url in self.start_urls:
            yield scrapy.Request(url, meta=self._playwright_meta('li.product'), callback=self.parse)

    def parse(self, response):
        products = response.css('li.product')
        current_page = response.meta.get('page', 1)
        self.logger.info(f'Страница {current_page}/{self.max_pages}: найдено товаров {len(products)}')

        for product in products:
            title = (product.css('h2.woocommerce-loop-product__title::text').get() or '').strip() or None
            price_raw = (product.css('.price ins .woocommerce-Price-amount bdi::text').getall()
                         or product.css('.price .woocommerce-Price-amount bdi::text').getall()[:1])
            price = parse_price(''.join(price_raw)) if price_raw else None
            url = product.css('a.woocommerce-LoopProduct-link::attr(href)').get()
            url = response.urljoin(url) if url else None

            base = dict(title=title, price=price, url=url, rating=None, description='', category=None)

            if self.details and url:
                yield scrapy.Request(
                    url, callback=self.parse_detail, errback=self.detail_failed,
                    meta=self._playwright_meta('h1.product_title', base=base),
                    dont_filter=True,
                )
            else:
                yield ProductItem(**base)

        if current_page >= self.max_pages:
            self.logger.info(f'Достигнут лимит страниц ({self.max_pages})')
            return

        next_page = response.css('a.next.page-numbers::attr(href)').get()
        if not next_page:
            self.logger.info('Следующей страницы нет. Останавливаемся.')
            return

        yield scrapy.Request(
            response.urljoin(next_page), callback=self.parse,
            meta=self._playwright_meta('li.product', page=current_page + 1),
        )

    def parse_detail(self, response):
        base = dict(response.meta['base'])

        description = ' '.join(
            t.strip() for t in response.css(
                'div.woocommerce-product-details__short-description ::text').getall() if t.strip())
        if not description:
            description = ' '.join(
                t.strip() for t in response.css('#tab-description ::text').getall() if t.strip())
        base['description'] = description      

        rating = (response.css('.woocommerce-product-rating .star-rating strong.rating::text').get()
                  or response.css('.woocommerce-product-rating .star-rating::attr(aria-label)').get()
                  or response.css('.star-rating::attr(aria-label)').get())
        base['rating'] = parse_rating(rating)     

        categories = [c.strip() for c in response.css('span.posted_in a::text').getall() if c.strip()]
        base['category'] = ', '.join(categories) or None

        if base['rating'] is None:
            self.crawler.stats.inc_value('parse/rating_missing')
        if not base['description']:
            self.crawler.stats.inc_value('parse/description_missing')
        yield ProductItem(**base)

    def detail_failed(self, failure):
        self.logger.warning(f'Карточка недоступна: {failure.request.url} ({failure.value!r})')
        self.crawler.stats.inc_value('parse/detail_failed')
        yield ProductItem(**failure.request.meta['base'])
