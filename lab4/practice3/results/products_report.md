# Результаты тематического моделирования: products

**Задача:** Автоматически сгруппировать ассортимент интернет-магазина спортивной одежды по названиям и описаниям и сверить найденные темы с реальными категориями каталога.

**Корпус:** 182 документов после очистки, дедупликации и лемматизации.

## Сравнение методов

| Метод | K | Coherence c_v |
|---|---|---|
| LDA | 19 | 0.6591 |
| NMF | 6 | 0.4655 |

Выше coherence у **LDA** (разница 0.1936). Coherence - не единственный критерий: темы оценивались и по интерпретируемости (см. таблицы ниже).

## Темы и их интерпретация

### LDA (K=19, Coherence c_v = 0.6591)

| № | Название темы | Ключевые слова | Товаров | Доля | Медиана цены, $ | Характерный хаб/категория (×lift) |
|---|---|---|---|---|---|---|
| 1 | Худи и свитшоты | hoodie, variable, sweatshirt, active, neck, tank, backpack, simple, gym, weather | 23 | 13% | 57.0 | Hoodies & Sweatshirts (12 из 23, ×6.8) |
| 15 | Куртки и брюки (Capri) | jacket, variable, capri, tone, gym, pullover, running, tank, sweatshirt, light | 20 | 11% | 56.6 | Jackets (6 из 20, ×5.0) |
| 17 | Майки (Tanks) | tank, variable, fitness, fleece, hooded, cooltech, compete, jacket, elements, pant | 20 | 11% | 31.5 | Tanks (6 из 20, ×5.5) |
| 8 | Штаны для йоги | pant, variable, yoga, workout, parachute, sport, top, short, jacket, orestes | 17 | 9% | 48.0 | Pants/Clothing (4 из 17, ×6.1) |
| 16 | Шорты | short, variable, running, compression, light, fit, zip, jacket, gym, cooltech | 15 | 8% | 40.0 | Shorts (6 из 15, ×12.1) |
| 14 | Футболки (Tees) | tee, variable, evercool, fitness, heattec, sleeve, helios, endurance, orestes, yoga | 14 | 8% | 29.0 | Tees (6 из 14, ×7.1) |
| 4 | Спортивные часы | watch, simple, analog, sport, compete, track, tote, endurance, jacket, summit | 13 | 7% | 49.0 | Watches (5 из 13, ×14.0) |
| 5 | Сумки и аксессуары | bag, zip, simple, messenger, full, shoulder, tote, fit, variable, sweatshirt | 9 | 5% | 45.0 | - |
| 3 | Инвентарь для фитнеса и йоги | sprite, simple, yoga, ball, stasis, strap, foot, foam, watch, sport | 8 | 4% | 20.0 | Fitness Equipment (8 из 8, ×14.0) |
| 7 | Рюкзаки | backpack, summit, simple, sleeve, top, variable, tee, jacket, kit, gym | 6 | 3% | 37.0 | Bags (3 из 6, ×13.0) |
| 2 | Футболки и спортивные бра | endurance, variable, running, atomic, fit, tee, neck, bra, tank, fitness | 5 | 3% | 29.0 | Tees (3 из 5, ×9.9) |
| 19 | Шорты и йога-аксессуары | yoga, short, variable, bag, simple, tee, neck, pant, sprite, jacket | 5 | 3% | 29.0 | - |
| 13 | Майки и спортивные бра | gym, variable, tank, sports, bra, evercool, pant, tee, endurance, sweatshirt | 5 | 3% | 29.0 | Tanks (3 из 5, ×10.9) |
| 9 | Разная одежда и аксессуары | variable, tank, weather, purpose, helios, endurance, short, sports, capri, workout | 4 | 2% | 44.5 | - |
| 6 | Фитнес-резинки и мячи | band, lumaflex, simple, kit, drawstring, dual, ball, variable, short, tee | 4 | 2% | 17.5 | Fitness Equipment (3 из 4, ×10.5) |
| 18 | Спортивные бра и топы | top, variable, elements, bra, shell, trek, orestes, compete, fitness, hoodie | 4 | 2% | 52.0 | - |
| 11 | Футболки и худи | neck, tee, lumatech, variable, ryker, crew, compete, hoodie, full, zip | 4 | 2% | 32.0 | - |
| 10 | Сумки и брюки | duffle, simple, track, pant, variable, lumatech, crew, tee, fitness, neck | 3 | 2% | 45.0 | - |
| 12 | Свитшоты и пуловеры | pullover, variable, sweatshirt, sleeve, backpack, tank, simple, weather, gym, light | 3 | 2% | 57.0 | - |

**Типичные документы по темам:**

- Тема 1: Marco Lightweight Active Hoodie | Stark Fundamental Hoodie | Abominable Hoodie
- Тема 15: Orion Two-Tone Fitted Jacket | Kenobi Trail Jacket | Stellar Solar Jacket
- Тема 17: Erikssen CoolTech™ Fitness Tank | Nona Fitness Tank | Sinbad Fitness Tank
- Тема 8: Ida Workout Parachute Pant | Karmen Yoga Pant | Zeppelin Yoga Pant
- Тема 16: Angel Light Running Short | Echo Fit Compression Short | Ana Running Short
- Тема 14: Deion Long-Sleeve EverCool™ Tee | Helios EverCool™ Tee | Elisa EverCool™ Tee
- Тема 4: Compete Track Tote | Luma Analog Watch | Aim Analog Watch
- Тема 5: Push It Messenger Bag | Wayfarer Messenger Bag | Savvy Shoulder Tote
- Тема 3: Sprite Yoga Strap 8 foot | Sprite Yoga Strap 6 foot | Sprite Yoga Strap 10 foot
- Тема 7: Crown Summit Backpack | Gabrielle Micro Sleeve Top | Driven Backpack
- Тема 2: Atomic Endurance Running Tee (V-neck) | Lucia Cross-Fit Bra | Atomic Endurance Running Tee (Crew-Neck)
- Тема 19: Lono Yoga Short | Troy Yoga Short | Hawkeye Yoga Short
- Тема 13: Erica Evercool Sports Bra | Sparta Gym Tank | Tiberius Gym Tank
- Тема 9: Helios Endurance Tank | Argus All-Weather Tank | Livingston All-Purpose Tight
- Тема 6: Harmony Lumaflex™ Strength Band Kit | Quest Lumaflex™ Band | Dual Handle Cardio Ball
- Тема 18: Prima Compete Bra Top | Electra Bra Top | Nadia Elements Shell
- Тема 11: Ryker LumaTech™ Tee (Crew-neck) | Ryker LumaTech™ Tee (V-neck) | Karissa V-Neck Tee
- Тема 10: Overnight Duffle | Impulse Duffle | Joust Duffle Bag
- Тема 12: Ariel Roll Sleeve Sweatshirt | Mars HeatTech™ Pullover | Mona Pullover Hoodlie

**Проверка по эталону (категориям каталога, не использовались при обучении):** purity = 0.43 (без модели, по самой частой метке: 0.12), NMI = 0.51 (182 документов, 20 эталонных меток).

**Кластеры (K-Means по матрице "документ - тема"):** k = 8 (по silhouette = 0.42); размеры: {0: 25, 1: 18, 2: 13, 3: 21, 4: 16, 5: 28, 6: 8, 7: 53}.

### NMF (K=6, Coherence c_v = 0.4655)

| № | Название темы | Ключевые слова | Товаров | Доля | Медиана цены, $ | Характерный хаб/категория (×lift) |
|---|---|---|---|---|---|---|
| 2 | Брюки и штаны для йоги/фитнеса | pant, yoga, variable, gym, parachute, sport, simple, sprite, track, lumatech | 51 | 28% | 43.0 | New Luma Yoga Collection (8 из 51, ×3.6) |
| 5 | Худи и свитшоты | hoodie, pullover, variable, sweatshirt, compete, active, neck, trek, full, capri | 35 | 19% | 54.0 | Hoodies & Sweatshirts (13 из 35, ×4.8) |
| 4 | Шорты | short, running, yoga, variable, fitness, drawstring, compression, gym, sports, purpose | 28 | 15% | 33.8 | Shorts (6 из 28, ×6.5) |
| 3 | Футболки (Tees) | tee, fitness, variable, endurance, neck, evercool, lumatech, heattec, gym, sleeve | 27 | 15% | 29.0 | Tees (11 из 27, ×6.7) |
| 6 | Куртки и ветровки | jacket, variable, yoga, zip, fleece, elements, tone, trek, full, pullover | 21 | 12% | 60.0 | Jackets (8 из 21, ×6.3) |
| 1 | Спортивные майки (Tanks) | tank, variable, fitness, gym, endurance, weather, compete, cooltech, helios, capri | 20 | 11% | 29.0 | Tanks (10 из 20, ×9.1) |

**Типичные документы по темам:**

- Тема 2: Caesar Warm-Up Pant | Cora Parachute Pant | Crown Summit Backpack
- Тема 5: Miko Pullover Hoodie | Hera Pullover Hoodie | Stark Fundamental Hoodie
- Тема 4: Artemis Running Short | Apollo Running Short | Ana Running Short
- Тема 3: Elisa EverCool™ Tee | Deion Long-Sleeve EverCool™ Tee | Helios EverCool™ Tee
- Тема 6: Olivia 1/4 Zip Light Jacket | Orion Two-Tone Fitted Jacket | Kenobi Trail Jacket
- Тема 1: Argus All-Weather Tank | Antonia Racer Tank | Breathe-Easy Tank

**Проверка по эталону (категориям каталога, не использовались при обучении):** purity = 0.34 (без модели, по самой частой метке: 0.12), NMI = 0.39 (182 документов, 20 эталонных меток).

**Кластеры (K-Means по матрице "документ - тема"):** k = 7 (по silhouette = 0.74); размеры: {0: 51, 1: 25, 2: 19, 3: 28, 4: 20, 5: 24, 6: 15}.
