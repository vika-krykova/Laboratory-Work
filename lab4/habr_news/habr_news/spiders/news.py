import scrapy
from datetime import datetime, timedelta

from habr_news.items import NewsItem
from habr_news.utils import parse_count


class NewsSpider(scrapy.Spider):
    name = 'news'
    allowed_domains = ['habr.com']
    start_urls = ['https://habr.com/ru/articles/']

    def __init__(self, keywords=None, days=7, max_pages=12, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.keywords = [k.strip().lower() for k in keywords.split(',') if k.strip()] if keywords else []
        self.days = int(days)
        self.max_pages = int(max_pages)
        self.cutoff_date = datetime.now() - timedelta(days=self.days)
        self.logger.info(f'Фильтр: keywords={self.keywords}, days={self.days}, max_pages={self.max_pages}')

    def closed(self, reason):
        count = self.crawler.stats.get_value('item_scraped_count', 0)
        if count < 100:
            self.logger.warning(f'!!! ВНИМАНИЕ: собрано только {count} items (требуется 100+)')
        else:
            self.logger.info(f'OK: собрано {count} items (требуется 100+)')

    @staticmethod
    def _first_text(article, *selectors):
        for sel in selectors:
            value = article.css(sel).get()
            if value and value.strip():
                return value.strip()
        return None

    def parse(self, response):
        articles = response.css('article.tm-articles-list__item')
        current_page = response.meta.get('page', 1)
        self.logger.info(f'Страница {current_page}/{self.max_pages}: найдено статей {len(articles)}')

        for article in articles:
            title_parts = article.css('a.tm-title__link ::text').getall()
            title = ' '.join(t.strip() for t in title_parts if t.strip()) or None
            url = article.css('a.tm-title__link::attr(href)').get()
            date_str = article.css('time::attr(datetime)').get()

            summary_parts = article.css('div.lead p::text').getall()
            summary = ' '.join(s.strip() for s in summary_parts if s.strip())[:500] or None

            hub_spans = article.css('a.tm-publication-hub__link > span:first-child::text').getall()
            hub = ', '.join(h.strip() for h in hub_spans if h.strip()) or None

            votes = parse_count(self._first_text(article, '.tm-votes-meter__value::text'))
            
            comments = parse_count(self._first_text(
                article, 
                '.tm-article-comments-counter-link__value::text',
                'a[href*="#comments"] .tm-icon-counter__value::text'
            ))
            
            views = parse_count(self._first_text(
                article,
                '.tm-icon-counter[title*="Просмотры"] .tm-icon-counter__value::text',
                '.tm-icon-counter[title*="просмотр"] .tm-icon-counter__value::text',
                '.tm-data-icons .tm-icon-counter__value::text'
            ))

            if not title or not url:
                self.logger.warning(f'Пропущена карточка без title/url на странице {current_page}')
                self.crawler.stats.inc_value('parse/skipped_no_title_or_url')
                continue

            if date_str:
                try:
                    pub_date = datetime.fromisoformat(date_str.replace('Z', '+00:00'))
                    if pub_date.tzinfo:
                        pub_date = pub_date.replace(tzinfo=None)
                    if pub_date < self.cutoff_date:
                        self.crawler.stats.inc_value('filter/dropped_by_date')
                        continue
                except ValueError as e:
                    self.logger.warning(f'Ошибка парсинга даты "{date_str}": {e}')

            if self.keywords:
                haystack = (title + ' ' + (summary or '')).lower()
                if not any(kw in haystack for kw in self.keywords):
                    self.crawler.stats.inc_value('filter/dropped_by_keywords')
                    continue

            yield NewsItem(
                title=title, url=response.urljoin(url), date=date_str, summary=summary,
                source='Habr', hub=hub, votes=votes, views=views, comments=comments,
            )

        if current_page >= self.max_pages:
            self.logger.info(f'Достигнут лимит страниц ({self.max_pages}). Останавливаемся.')
            return

        page_links = response.css('div.tm-pagination a::attr(href)').getall()
        if not page_links:
            self.logger.info('Ссылок пагинации не найдено. Останавливаемся.')
            return

        next_url = page_links[-1]
        self.logger.info(f'Переход на страницу {current_page + 1}: {next_url}')
        yield response.follow(next_url, callback=self.parse, meta={'page': current_page + 1})
