import ftfy
from itemadapter import ItemAdapter
from scrapy.exceptions import DropItem

from habr_news.utils import parse_price


class CleaningPipeline:
    TEXT_FIELDS = ('title', 'summary', 'hub', 'description', 'category')

    def process_item(self, item, spider):
        adapter = ItemAdapter(item)

        for field in self.TEXT_FIELDS:
            if field in adapter.field_names():
                value = adapter.get(field)
                if value:
                    adapter[field] = ' '.join(ftfy.fix_text(value).split())
                elif field in ('summary', 'description'):
                    adapter[field] = ''     

        if adapter.get('title'):
            adapter['title_norm'] = adapter['title'].lower()
        return item


class DuplicationPipeline:
    def __init__(self):
        self.seen_urls = set()

    def process_item(self, item, spider):
        url = ItemAdapter(item).get('url')
        if url in self.seen_urls:
            spider.crawler.stats.inc_value('pipeline/dropped_duplicates')
            raise DropItem(f'Дубликат: {url}')
        self.seen_urls.add(url)
        return item


class ValidationPipeline:
    REQUIRED = ('title', 'url')

    def process_item(self, item, spider):
        adapter = ItemAdapter(item)
        for field in self.REQUIRED:
            if not adapter.get(field):
                spider.crawler.stats.inc_value('pipeline/dropped_invalid')
                raise DropItem(f'Отсутствует поле "{field}": {dict(item)}')

        if 'price' in adapter.field_names():
            adapter['price'] = parse_price(adapter.get('price'))
            if adapter['price'] is None:
                spider.crawler.stats.inc_value('pipeline/price_missing')
        return item
