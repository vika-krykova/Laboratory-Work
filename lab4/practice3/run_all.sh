#!/usr/bin/env bash
# Полный воспроизводимый прогон практики 3 (Linux/macOS; на Windows - те же команды в PowerShell).
set -e

echo "=== 1. Анализ новостей (с названиями тем) ==="
python topic_modeling.py --dataset news --compare --topics auto --labels results/news_labels_template.json --output results/news

echo "=== 2. Анализ товаров (с названиями тем) ==="
python topic_modeling.py --dataset products --compare --topics auto --labels results/products_labels_template.json --output results/products

echo "=== 3. Контрольный эксперимент (смешанный корпус) ==="
python topic_modeling.py --dataset mixed --compare --topics 10 --output results/mixed

echo "Готово! Смотрите результаты в папке results/ (*_report.md, графики и таблицы)."