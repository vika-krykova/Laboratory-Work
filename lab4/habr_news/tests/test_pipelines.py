import pytest
from scrapy.exceptions import DropItem
from scrapy.statscollectors import MemoryStatsCollector

from habr_news.items import NewsItem, ProductItem
from habr_news.pipelines import CleaningPipeline, DuplicationPipeline, ValidationPipeline


class FakeCrawler:
    def __init__(self):
        self.stats = MemoryStatsCollector.__new__(MemoryStatsCollector)
        self.stats._stats = {}


class FakeSpider:
    def __init__(self):
        self.crawler = FakeCrawler()


def test_cleaning_fixes_mojibake_spaces_and_adds_title_norm():
    item = NewsItem(title='  The Mona Lisa doesnâ€™t   have\n eyebrows  ', summary=None, hub='AI,  ML')
    out = CleaningPipeline().process_item(item, FakeSpider())
    assert out['title'] == "The Mona Lisa doesn't have eyebrows"
    assert out['title_norm'] == out['title'].lower()     
    assert out['title'] != out['title_norm']            
    assert out['summary'] == ''                         
    assert out['hub'] == 'AI, ML'


def test_cleaning_product_description_empty_not_none():
    out = CleaningPipeline().process_item(ProductItem(title='Hoodie', description=None), FakeSpider())
    assert out['description'] == ''


def test_duplication_drops_second_url_and_counts():
    spider, pipe = FakeSpider(), DuplicationPipeline()
    pipe.process_item(NewsItem(url='https://x/1'), spider)
    with pytest.raises(DropItem):
        pipe.process_item(NewsItem(url='https://x/1'), spider)
    assert spider.crawler.stats.get_value('pipeline/dropped_duplicates') == 1
    pipe.process_item(NewsItem(url='https://x/2'), spider)    


@pytest.mark.parametrize('field', ['title', 'url'])
def test_validation_drops_missing_required(field):
    data = {'title': 'T', 'url': 'https://x'}
    data[field] = ''
    with pytest.raises(DropItem):
        ValidationPipeline().process_item(NewsItem(**data), FakeSpider())


def test_validation_price_is_float_or_none():
    spider, pipe = FakeSpider(), ValidationPipeline()
    ok = pipe.process_item(ProductItem(title='A', url='u', price='$69.00'), spider)
    bad = pipe.process_item(ProductItem(title='B', url='u2', price='n/a'), spider)
    assert ok['price'] == 69.0 and isinstance(ok['price'], float)
    assert bad['price'] is None
    assert spider.crawler.stats.get_value('pipeline/price_missing') == 1
