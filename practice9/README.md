# Практика 9: сквозной пайплайн рекомендательной системы

Ежедневный пайплайн на Apache Airflow + PostgreSQL в Docker Compose. Бизнес-логика - рекомендательная система из практики 7 (popular, content, SVD, ALS). Данные идут по цепочке задач, каждая передает результат следующей через слои на диске и таблицы в базе.

```
collect --> clean --> enrich --> train --> load --> report --> notify (только при сбое)
  raw      staging   enriched   results    БД      дашборд     алерт в чат
```

| Задача | Что делает | Выход |
|---|---|---|
| collect | скачивает ml-latest-small с ретраями и кэшем (режимы download, synthetic, local), пишет файлы как есть и manifest.json с sha256 | data/raw/ДАТА/ |
| clean | валидация входа, приведение типов, дедупликация, карантин битых строк | data/staging/ДАТА/, data/quarantine/ДАТА/ |
| enrich | признаки фильмов: число оценок, средняя оценка, год, теги, текст для TF-IDF; показатели качества данных | data/enriched/ДАТА/ |
| train | запуск recsys.py на очищенных данных: popular, content, svd, als, метрики по сегментам | data/results/ДАТА/ |
| load | идемпотентная загрузка в PostgreSQL | таблицы stg_ratings, stg_movies, metrics_daily, ops_quarantine |
| report | HTML-дашборд: статусы задач, метрики моделей, карантин, дрейф, алерты, стоимость | reports/dashboard.html |
| notify | срабатывает при падении любой задачи (trigger_rule=one_failed), отправляет алерт в чат и помечает прогон как упавший | сообщение в чат |

## Структура проекта

```text
practice9/
├── dags/daily.py            DAG: только порядок, расписание, ретраи и таймауты
├── pipeline/
│   ├── collect.py           сбор данных (задача 1)
│   ├── clean.py             очистка и карантин (задача 2)
│   ├── enrich.py            обогащение (задача 3)
│   ├── train.py             обучение моделей через recsys.py (задача 4)
│   ├── load.py              загрузка в базу (задача 5)
│   ├── report.py            дашборд (задача 6)
│   ├── schemas.py           контракты данных и исключения
│   ├── io.py                конфиг, слои данных, работа с базой
│   ├── monitor.py           JSON-логи, метрики, алерты, задача notify
│   ├── run.py               запуск всего пайплайна без Airflow
│   └── data.py, models.py, evaluate.py, metrics.py, eda.py   библиотека практики 7
├── recsys.py                CLI обучения и оценки моделей (практика 7)
├── tests/                   test_schemas, test_clean, test_metrics, test_pipeline
├── scripts/experiments.py   автоматическая проверка сбоями
├── docs/experiments.md      результаты проверки сбоями
├── docs/screenshots/        скриншоты для сдачи (см. ниже)
├── config.yaml              источник, пути, пороги, расписание, владельцы задач
├── .env.example             шаблон переменных окружения (без секретов)
├── docker-compose.yml, Dockerfile, requirements.txt
└── README.md
```

В DAG нет логики: каждая задача - это PythonOperator, который вызывает функцию из pipeline/. Любую задачу можно запустить и отладить отдельно, без оркестратора.

## Запуск

Нужны Docker и Docker Compose v2.

```bash
cp .env.example .env
docker compose up -d --build
```

Откройте http://localhost:8080, войдите с логином и паролем из AIRFLOW_ADMIN_USER и AIRFLOW_ADMIN_PASSWORD (файл .env), найдите DAG recsys_daily_pipeline. DAG включен сразу, расписание 0 3 * * * (каждый день в 03:00), чтобы запустить сразу, нажмите Trigger DAG или выполните:

```bash
docker compose exec airflow-scheduler airflow dags trigger recsys_daily_pipeline
```

Разовый запуск всего пайплайна без Airflow:

```bash
docker compose run --rm pipeline
```

После прогона дашборд лежит в reports/dashboard.html. На Linux каталог reports может понадобиться открыть на запись: `chmod 777 reports`.

Остановка: `docker compose down` (данные сохраняются в volume), полная очистка: `docker compose down -v`.

### Без Docker

```bash
pip install -r requirements.txt
export DB_URL=sqlite:///data/local.db
python -m pipeline.run --ds 2026-01-01
python -m pipeline.run --only clean,enrich
python -m pytest tests -q
python scripts/experiments.py
```

## Конфигурация и секреты

- config.yaml читается в коде (pipeline/io.py): источник и режим сбора, таймауты и ретраи, пороги валидации, параметры обучения, расписание, владельцы задач, цена CPU-часа.
- Все пути данных задаются одним параметром paths.data_dir: внутри него создаются raw, staging, enriched, results, quarantine и cache. Дашборды пишутся в paths.reports_dir.
- Любое значение можно переопределить переменной окружения вида CFG__раздел__ключ, например CFG__source__timeout_s=1 или CFG__source__mode=synthetic. Так проводятся эксперименты со сбоями.
- Секреты хранятся только в .env (файл в .gitignore). В docker-compose.yml нет ни одного пароля: значения берутся через env_file и подстановки вида ${POSTGRES_PASSWORD}, а если переменная не задана, compose остановится с понятным сообщением.
- Чат для алертов настраивается в .env: пара ALERT_TELEGRAM_TOKEN и ALERT_TELEGRAM_CHAT_ID либо ALERT_WEBHOOK_URL (формат Slack и Mattermost).

## Надежность

**Идемпотентность.** stg_ratings и stg_movies загружаются через INSERT ... ON CONFLICT DO UPDATE по ключу, metrics_daily и ops_quarantine перезаписываются партицией дня (DELETE и INSERT в одной транзакции). Слои на диске пишутся во временную папку и подменяются целиком, поэтому упавший прогон не оставляет полупустых данных. Повторный запуск не меняет число строк (тест test_end_to_end_and_rerun_is_idempotent, эксперимент 5).

**Валидация схемы.** На входе (pipeline/clean.py): сначала проверяется набор колонок, при отсутствии колонки задача падает с сообщением вида "нет обязательных колонок ['rating']". Если более 50% значений поля не числа, это считается изменением схемы источника и тоже приводит к падению. На выходе каждой задачи (clean, enrich, train, load) данные проверяются по контрактам из pipeline/schemas.py: колонки, типы, обязательность полей, уникальность ключа, диапазоны. Ошибка схемы не повторяется (AirflowFailException), потому что повтор ничего не исправит.

**Пустой вход.** Пустой файл или пустой результат очистки дают отдельную ошибку EMPTY_INPUT с текстом "пустой результат" и алерт P1. Прогон помечается как неуспешный, база не затирается.

**Карантин.** Строки с пустыми значениями, нечисловыми значениями, рейтингом вне 0,5-5 (с шагом 0,5), неверной датой и оценки несуществующих фильмов не роняют прогон: они сохраняются в data/quarantine/ДАТА/quarantine.csv и в таблицу ops_quarantine с причиной. Корректные строки идут дальше. Доля карантина выше порога warn_quarantine_share дает алерт P3.

**Ретраи.** Временные сбои скачивания (таймаут, обрыв, ответы 5xx и 429 с учетом Retry-After) повторяются внутри collect с экспоненциальной паузой. В DAG настроены retries=3 с экспоненциальной задержкой, execution_timeout, catchup=False и max_active_runs=1, поэтому запуски не накладываются друг на друга.

## Наблюдаемость

**Структурированные логи.** Каждое событие - одна JSON-строка с полями ts, level, event, run_id, task, status, rows_in, rows_out, duration_s (а при сбое еще reason). Пример события завершения:

```json
{"ts": "2026-01-01T03:00:12+00:00", "level": "INFO", "event": "task_finished", "run_id": "scheduled__2026-01-01T03:00:00+00:00", "task": "clean", "ds": "2026-01-01", "status": "success", "rows_in": 100836, "rows_out": 100836, "quarantined": 0, "duration_s": 1.9}
```

**Метрики.** После каждой задачи в таблицу ops_task_runs пишутся status, rows_in, rows_out, quarantined, duration_s и дополнительные показатели (например, средняя оценка и доля оценок 4 и выше для контроля дрейфа). Метрики качества моделей лежат в metrics_daily. Посмотреть все это можно в дашборде reports/dashboard.html или запросом:

```sql
SELECT task, status, rows_in, rows_out, quarantined, duration_s FROM ops_task_runs ORDER BY started_at DESC;
```

**Алерты.** Уровни: P1 (пустой результат, падение задачи) и P2 уходят в чат, P3 (рост карантина, ни одна модель не лучше бейзлайна) пишется в лог и таблицу ops_alerts. Задача notify с trigger_rule="one_failed" срабатывает при падении любой задачи, отправляет сообщение в чат один раз за прогон (если алерт по этому прогону уже был отправлен, дубль не создается) и помечает прогон как упавший.

**Отчет.** Задача report строит дашборд: статусы последнего прогона, метрики моделей, причины карантина, динамика качества данных, состояние таблиц, последние алерты, владельцы задач и оценка стоимости прогона.

## Проверка сбоями

Результаты автоматического прогона лежат в [docs/experiments.md](docs/experiments.md) (таблица "что сломали, что ожидали, что получили"). Покрыты: удаленная колонка, таймаут 1 секунда, недоступная сеть, двойной запуск, пустой файл, подмена типа поля, смесь корректных и битых строк. Скрипт scripts/experiments.py запускает пайплайн на SQLite с небольшим синтетическим набором, никакого Docker не требуется.

## Скриншоты

Скриншоты, подтверждающие работу пайплайна и проверку сбоями, лежат в `docs/screenshots/`:

- [`1_success.jpg`](docs/screenshots/1_success.jpg) — успешный прогон DAG (все задачи зеленые, `notify` пропущен);
- [`2_validation_error.jpg`](docs/screenshots/2_validation_error.jpg) — падение `clean` при отсутствии колонки `rating` (ошибка схемы);
- [`3_network_fail.jpg`](docs/screenshots/3_network_fail.jpg) — недоступная база данных: задача `load` ушла в `up_for_retry`;
- [`4_retries.jpg`](docs/screenshots/4_retries.jpg) — граф с задачей `train`, которая ушла в ретраи (желтый статус);
- [`4_timeout.jpg`](docs/screenshots/4_timeout.jpg) — лог с ошибкой `AirflowTaskTimeout: Timeout, PID: 198`;
- [`5_idempotency.jpg`](docs/screenshots/5_idempotency.jpg) — число строк в `stg_ratings` до и после повторного запуска (не изменилось);
- [`6_empty_input.jpg`](docs/screenshots/6_empty_input.jpg) — подача пустого файла: ошибка `EMPTY_INPUT`, база не затерта.

## Критерии приемки

| Пункт | Где |
|---|---|
| Запуск одной командой, секреты не в git | раздел "Запуск", .env.example, docker-compose.yml |
| Повторный запуск не дублирует | load.py, тест и эксперимент 5 |
| Валидация схемы на входе и выходе | clean.py, schemas.py, эксперименты 1 и 6 |
| Карантин | clean.py, эксперимент 7 |
| Структурированные логи, rows_in и rows_out | monitor.py, ops_task_runs |
| Алерт в чат | monitor.py, задача notify |
| Дашборд | report.py, reports/dashboard.html |
| Искусственный сбой обработан | docs/experiments.md |
| Стоимость прогона | дашборд (цена CPU-часа в config.yaml) |
| Владелец у каждой задачи | owners в config.yaml, параметр owner в DAG |

## Ограничения

- ml-latest-small - статичный набор, поэтому ежедневный прогон каждый раз получает одни и те же данные. Идемпотентность как раз гарантирует, что результат при этом не меняется. Режим source.mode=synthetic позволяет запускать пайплайн без интернета.
- stg_ratings накапливается (upsert): оценки, удаленные в источнике, из staging не исчезают.
- Дрейф данных отслеживается упрощенно: на дашборде видны средняя оценка и доля оценок 4 и выше по дням, автоматических порогов нет.
- Airflow работает с LocalExecutor и одним планировщиком, для больших объемов нужен CeleryExecutor или KubernetesExecutor.
- Стоимость прогона оценивается по допущению о цене CPU-часа из config.yaml.
