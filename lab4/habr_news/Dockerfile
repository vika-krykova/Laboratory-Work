FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

RUN apt-get update && \
    apt-get install -y --no-install-recommends libatomic1 && \
    rm -rf /var/lib/apt/lists/*

RUN playwright install --with-deps chromium

COPY habr_news/ ./habr_news/
COPY tests/ ./tests/
COPY run_spider.py scrapy.cfg pytest.ini ./

CMD ["python", "run_spider.py", "--spider", "news", "--days", "365", "--output", "output/news.json", "output/news.csv"]
