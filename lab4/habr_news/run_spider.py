import argparse
import os
import sys

from scrapy.crawler import CrawlerProcess
from scrapy.utils.project import get_project_settings

FORMATS = {'.json': 'json', '.csv': 'csv', '.jsonl': 'jsonlines'}


def build_feeds(outputs):
    feeds = {}
    for path in outputs:
        ext = os.path.splitext(path)[1].lower()
        if ext not in FORMATS:
            raise SystemExit(f'Неподдерживаемое расширение "{ext}" у {path}. Допустимо: {", ".join(FORMATS)}')
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        feeds[path] = {'format': FORMATS[ext], 'overwrite': True, 'encoding': 'utf-8'}
    return feeds


def print_summary(stats, outputs, min_items):
    count = stats.get('item_scraped_count', 0)
    rows = [
        ('Собрано записей', count),
        ('Отброшено дубликатов', stats.get('pipeline/dropped_duplicates', 0)),
        ('Отброшено валидатором', stats.get('pipeline/dropped_invalid', 0)),
        ('Отсеяно по дате (--days)', stats.get('filter/dropped_by_date', 0)),
        ('Отсеяно по --keywords', stats.get('filter/dropped_by_keywords', 0)),
        ('Цена не распознана (None)', stats.get('pipeline/price_missing', 0)),
        ('Без рейтинга', stats.get('parse/rating_missing', 0)),
        ('Без описания', stats.get('parse/description_missing', 0)),
        ('Повторные запросы (retry)', stats.get('retry/count', 0)),
        ('HTTP 429', stats.get('downloader/response_status_count/429', 0)),
        ('HTTP 503', stats.get('downloader/response_status_count/503', 0)),
        ('Причина остановки', stats.get('finish_reason')),
    ]
    print('\n' + '=' * 46 + '\nИТОГ СБОРА\n' + '=' * 46)
    for name, value in rows:
        print(f'{name:<30} {value}')
    print('Файлы: ' + ', '.join(outputs))
    verdict = 'OK' if count >= min_items else f'МАЛО ДАННЫХ (порог {min_items})'
    print(f'Результат: {verdict}\n' + '=' * 46)


def main():
    parser = argparse.ArgumentParser(description='Run web scraping spiders')
    parser.add_argument('--spider', required=True, choices=['news', 'ecommerce'], help='Spider to run')
    parser.add_argument('--keywords', help='Keywords for news (comma-separated)')
    parser.add_argument('--days', type=int, default=7,
                        help='Days back for news (default 7; для объёма 100+ на Хабре используйте 365)')
    parser.add_argument('--category', help='Category for ecommerce (не влияет на учебный сайт)')
    parser.add_argument('--stores', help='Stores for ecommerce (не влияет на учебный сайт)')
    parser.add_argument('--max-pages', type=int, default=None,
                        help='Лимит страниц пагинации (news: 12, ecommerce: 22 по умолчанию)')
    parser.add_argument('--no-details', action='store_true',
                        help='ecommerce: не открывать карточки товаров (быстрее, но без description/rating/category)')
    parser.add_argument('--min-items', type=int, default=100,
                        help='Порог числа записей; если меньше — код возврата 1 (по умолчанию 100)')
    parser.add_argument('--output', required=True, nargs='+',
                        help='Один или несколько файлов (.json/.csv), напр.: --output out/news.json out/news.csv')
    args = parser.parse_args()

    if args.spider == 'news' and (args.category or args.stores):
        parser.error('--category/--stores относятся только к --spider ecommerce')
    if args.spider == 'ecommerce' and args.keywords:
        parser.error('--keywords относится только к --spider news')
    if args.spider == 'ecommerce' and args.category:
        print(f'ВНИМАНИЕ: --category "{args.category}" не влияет на выборку: '
              'scrapingcourse.com не поддерживает поиск, будет собран весь каталог.', file=sys.stderr)

    settings = get_project_settings()
    settings.set('FEEDS', build_feeds(args.output))
    process = CrawlerProcess(settings)

    extra = {} if args.max_pages is None else {'max_pages': args.max_pages}
    if args.spider == 'news':
        from habr_news.spiders.news import NewsSpider
        crawler = process.create_crawler(NewsSpider)
        process.crawl(crawler, keywords=args.keywords, days=args.days, **extra)
    else:
        from habr_news.spiders.ecommerce import EcommerceSpider
        crawler = process.create_crawler(EcommerceSpider)
        process.crawl(crawler, category=args.category, stores=args.stores,
                      details='0' if args.no_details else '1', **extra)

    process.start()

    stats = crawler.stats.get_stats()
    print_summary(stats, args.output, args.min_items)
    return 0 if stats.get('item_scraped_count', 0) >= args.min_items else 1


if __name__ == '__main__':
    sys.exit(main())
