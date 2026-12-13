FROM python:3.12-slim-bookworm

# Tesseract + языковые пакеты (eng и rus) + libglib2.0-0 на случай,
# если opencv-python-headless все же запросит glib на slim-образе.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
    tesseract-ocr tesseract-ocr-eng tesseract-ocr-rus \
    libglib2.0-0 \
 && rm -rf /var/lib/apt/lists/*

# Детерминизм: один поток Tesseract (OMP), один поток BLAS/MKL,
# фиксированный hash-seed. Настройки зашиты в образ,
# запускающему ничего задавать не нужно.
ENV OMP_THREAD_LIMIT=1 \
    OPENBLAS_NUM_THREADS=1 \
    MKL_NUM_THREADS=1 \
    PYTHONHASHSEED=0 \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip \
 && pip install --no-cache-dir -r requirements.txt \
 && pip check
COPY . .

# Одна команда: ingest -> router -> extract -> contract -> parquet -> metrics -> report.
# Это job, а не сервис: после прогона контейнер завершается, результаты в /app/outputs.
CMD ["python", "-m", "pipeline"]