# FULLSTACK-500 — История работы с AI (Этап M1)

**Дата:** 2026-12-18  
**Исполнитель:** Antigravity Local (AI coding assistant)  
**Режим:** CONTROLLED IMPLEMENTATION (M1.1 only, NO AUTO M1.2)  
**Гигиена:** Секреты, токены, учётные данные и персональные данные (PII) исключены.

---

## M1.1 — Financial Mathematics & Deterministic PRNG

### 1. Preflight и сверка с архитектурой v1.2.1
- Подтверждён Git HEAD (`ad78e84136876b7974146ce95d15a5c9f0a025a3`), чистое рабочее дерево, `0` remotes.
- Подтверждена целостность `architecture/SHA256SUMS.txt` (`9/9 OK`), `alembic check` (`0` drift) и baseline тестов (`24/24` Pytest, `18/18` unit без `DATABASE_URL`).
- Проведена сверка формул с `FINANCIAL_MODEL.md`, `DATABASE.md` и `ADAPTIVE_DEMAND.md`: противоречий нет; алгоритм PRNG (`SHA-256` на базе `game_sessions.rng_seed`) зафиксирован в замороженной архитектуре.

### 2. Реализация
- Создан `backend/app/domain/finance_math.py`: чистая финансовая математика на `Decimal` (`q2`/`q4`, `ROUND_HALF_UP`, MWAC, COGS с zero-tail reset, порча, P&L, `safe_withdrawable_amount`, `apply_owner_withdrawal`, `verify_daily_equity_invariants`).
- Создан `backend/app/domain/prng.py`: детерминированный `SHA-256` PRNG (stateless `derive_*` + `derive_demand_noise`, а также counter-mode `DeterministicPRNG` с сериализуемым `PRNGState` и `fork()`).
- Обновлён `backend/app/domain/__init__.py` и добавлен `hypothesis==6.123.1` в `backend/requirements.txt` согласно `TESTING_STRATEGY.md`.

### 3. Тестирование и фиксация
- Созданы `tests/unit/test_finance_math.py` (`9` тестов), `tests/unit/test_prng.py` (`8` тестов) и `tests/property/test_domain_properties.py` (`8` Hypothesis-тестов).
- После пересборки `backend` получено: `49 passed, 0 failed` за `2.18s` (`43/43` unit+property без `DATABASE_URL`), `alembic check` — `0` drift, `SHA256SUMS.txt` — `9/9 OK`, volume `fullstack500_pgdata` сохранён.
- Оформлены `docs/M1_1_IMPLEMENTATION_REPORT.md`, `docs/M1_TEST_RESULTS.md`, `docs/ai-history/M1_SESSION_LOG.md`, выполнен Secrets & PII Audit (`0` нарушений), создан коммит M1.1 и собран архив `FULLSTACK-500-M1.1-REVIEW.zip`.

---

## M1.2 — Adaptive Demand & Game Progression

### 1. Preflight и сверка с архитектурой v1.2.1
- Подтверждён Git HEAD (`1e555e1a64aebb6ebe0b72dae5415ba9f630b063`), чистое рабочее дерево, `0` remotes, `architecture/SHA256SUMS.txt` (`9/9 OK`), `alembic check` (`0` drift), baseline `49/49` Pytest (`43/43` без `DATABASE_URL`).
- Модули M1.1 (`finance_math.py`, `prng.py`) переиспользованы без изменений.

### 2. Реализация
- Создан `backend/app/domain/demand_engine.py`: 8-факторный детерминированный спрос, stock-cap, внутрикатегорийный переток `<= 20%` (`r <= 1.25`), дневная адаптация (`demand_index`, `perceived_ref_price`, `reputation`), объяснимые сигналы (`DemandExplanation`) и чистый сброс (`reset_adaptive_state`).
- Создан `backend/app/domain/basket_generator.py`: детерминированное разбиение продаж на корзины `Покупатель #1..#N` (`1–2` SKU, `1–2` ед./SKU) через `DeterministicPRNG` с разделением `STOCKOUT`/`TOO_EXPENSIVE` реакций.
- Создан `backend/app/domain/progression_rules.py`: правила апгрейда `Ларёк -> Магазин`, открытия 2-й/3-й точек, сетевой скидки (`+3%`/`+5%`, cap `15%`) и условий `WON`/`BANKRUPT`.
- Обновлён `backend/app/domain/__init__.py`.

### 3. Тестирование и фиксация
- Созданы `test_demand_engine.py` (`7`), `test_basket_generator.py` (`4`), `test_progression_rules.py` (`5`), `test_cross_module_domain.py` (`2` многодневные симуляции 14 и 30 дней) и добавлены `2` Hypothesis property-теста в `test_domain_properties.py`.
- Итог полного Pytest: **`69 passed, 0 failed` за `2.40s`** (`63/63` без `DATABASE_URL`), `alembic check` — `0` drift, `SHA256SUMS.txt` — `9/9 OK`, volume `fullstack500_pgdata` сохранён, Secrets & PII Audit — `0` нарушений.
- Оформлены отчёты, создан отдельный коммит M1.2 и собран верифицированный архив `FULLSTACK-500-M1.2-REVIEW.zip`.

---

## M1.3A — Architecture Amendment `v1.2.2` (Release Candidate)

### 1. Preflight и получение отчёта независимого аудита M1
- Подтверждён Git HEAD (`6be28f05d270b54fd9ca447aa350d2fdd28421a1`), чистое рабочее дерево, `architecture/SHA256SUMS.txt` (`9/9 OK`).
- При первичном Preflight полный отчёт аудита M1 отсутствовал — работа была корректно приостановлена до его предоставления владельцем.
- После получения полного отчёта (`REJECT`: `1 BLOCKER`, `3 HIGH`, `6 MEDIUM`, `3 LOW`, `3 INFO`, 16 замечаний `M1-F01`..`M1-F16`) проведён полный разбор и независимая расчётная проверка на 6 контрольных сценариях.

### 2. Архитектурные решения (`ADR-01`..`ADR-07`)
- Разработан алгоритм кумулятивного пула стоимости (`ADR-01`, `ADR-02`, `ADR-03`) с `carrying_value`, `cost_pool_qty`, `cost_pool_value` и точной целочисленной формулой `F(d)` в копейках; математически (телескопическая сумма) и численно (6 сценариев, включая 100 циклов и ёмкости 200/600 ед.) подтверждено нулевое расхождение `0.00` и независимость COGS от разбиения на чеки (включая частичные продажи).
- Формализованы `ADR-04` (точные ценовые сравнения до округления, поддержка `0.01`), `ADR-05` (консервация спроса `Primary demand = Actual sales + Final lost demand`, запрет дубликатов SKU), `ADR-06` (штраф репутации при ценовой отсечке, достоверные сигналы перетока, отсутствие реакций на невыставленные SKU, контракт PRNG и валидация агрегатов прогрессии) и `ADR-07` (`pytest-cov >= 95%`, 18 регрессионных сценариев, stateful Hypothesis).

### 3. Артефакты и соблюдение ограничений
- Обновлены документы `architecture/` (статус `v1.2.2 — RELEASE CANDIDATE`, не `FROZEN` до приёмки владельцем) и пересчитан `architecture/SHA256SUMS.txt`.
- Созданы `docs/architecture/M1_3A_ADR_REGISTER.md`, `docs/architecture/ARCHITECTURE_CHANGELOG_v1.2.2.md`, `docs/architecture/M1_3A_IMPACT_ANALYSIS.md`, `docs/M1_3A_IMPLEMENTATION_PLAN.md`.
- Исходный код `backend/`, `frontend/`, тесты, миграции и данные PostgreSQL не изменялись. Создан architecture-only коммит и собран архив `FULLSTACK-500-M1.3A-REVIEW.zip`.

---

## M1.3B — Economic Core Remediation (Architecture `v1.2.2 FROZEN`)

### 1. Preflight, воспроизведение дефектов и заморозка архитектуры
- Подтверждён Git HEAD (`694cb38c5e021bbc47ad76b05121ba0f0d8ae768`), чистое рабочее дерево, `architecture/SHA256SUMS.txt` (`9/9 OK`), `alembic check` (`0` drift), volume `fullstack500_pgdata` (`CreatedAt=2026-12-15T12:52:56Z`) и baseline тестов (`69/69`, `63/63` без `DATABASE_URL`).
- Зафиксированы фактические результаты «до исправления» на baseline `694cb38` для всех воспроизводимых дефектов (`M1-F01` — `M1-F08`, `M1-F10`, `M1-F12`, `M1-F13`).
- Выполнен отдельный architecture-freeze коммит **`49c09385252f53032d8c56051617602db0d5d8ff`**: 9 файлов `architecture/*.md` переведены в статус `FROZEN`, `ADR-01`..`ADR-07` отмечены `ACCEPTED`, пересчитан `architecture/SHA256SUMS.txt` (`9/9 OK`).

### 2. Исправление доменного ядра (`backend/app/domain/*`)
- `finance_math.py`: внедрена 5-польная авторитетная `InventoryPosition` (`carrying_value`, `cost_pool_qty`, `cost_pool_value`), кумулятивное целочисленное распределение `F(d)` в копейках для продаж и порчи, non-rebasing нулевых операций, границы `NUMERIC(14,2)`/`(14,4)` и локальный `decimal_context(prec=28, ROUND_HALF_UP)`.
- `demand_engine.py`: точные сравнения порогов (`1.05`, `1.20`, `1.25`, `1.80`) до округления, поддержка `0.01 ₽` без `ZeroDivisionError`, отклонение дубликатов `product_id`, консервация спроса `Primary demand == Actual sales + Final lost demand` с распределением наибольших остатков, сохранение ценового штрафа репутации при отсечке `> 1.80`, честные сигналы перетока (`added_units`, вычисленный `multiplier`/`None`), подавление реакций для `is_listed=False`.
- `basket_generator.py`: запрет дубликатов `product_id`, пропуск невыставленных SKU, использование `final_lost_demand_qty` для `STOCKOUT`.
- `prng.py`: сохранена SHA-256 replay-совместимость, задокументирована каноническая кодировка `len:str(part)|`, добавлены KAV-тесты (включая `2:42|3:day|1:1|` → `ddcbef406c213c735657484e5dc376e86b377db9b64233b42488dc4a642071f3`).
- `progression_rules.py`: отклонение противоречивых агрегатов (`active_stores_count == 0` при `has_tier2_store == True`, репутация вне `[0.00, 100.00]`).

### 3. Верификация, покрытие и фиксация
- В `backend/requirements.txt` добавлен `pytest-cov==6.0.0`.
- Покрытие `app.domain` при `DATABASE_URL=` (83 unit+property теста): **99.46% combined** (`99.69%` stmts, `98.75%` branches, порог `>= 95%` — `PASS`).
- Полная регрессия Pytest (включая 6 PostgreSQL-интеграционных тестов): **`89 passed, 0 failed`** (`4.14s`).
- Подтверждены «после исправления» все 11 воспроизведённых дефектов + KAV PRNG; `alembic check` (`0` drift), `architecture/SHA256SUMS.txt` (`9/9 OK`), volume `fullstack500_pgdata` не затронут, миграция `store_inventory` документально отложена до M2 по `OWNER GO`.
- Оформлены `docs/M1_3B_IMPLEMENTATION_REPORT.md`, `docs/M1_3B_REMEDIATION_MATRIX.md`, `docs/M1_3B_COVERAGE_REPORT.md`, обновлены `docs/M1_TEST_RESULTS.md` и `docs/TECHNICAL_DEBT.md`, выполнен Secrets & PII Audit (`0` нарушений), создан отдельный коммит M1.3B и собран архив `FULLSTACK-500-M1.3B-REVIEW.zip`.

---

## M1.3C — Final Domain Hardening (`R-01` — `R-07`)

### 1. Preflight и воспроизведение замечаний независимого аудита Gemini Cloud
- Подтверждён Git HEAD (`2a2eee5c651aebf87dd479f7ec2e183f7a7bded1`), чистое рабочее дерево, `architecture/SHA256SUMS.txt` (`9/9 OK`), `alembic check` (`0` drift), volume `fullstack500_pgdata` (`CreatedAt=2026-12-15T12:52:56Z`) и baseline `89/89` Pytest.
- При первичном Preflight Docker Engine был остановлен — выполнена корректная остановка до ручного запуска Docker Desktop владельцем (без автоматического запуска Docker).
- Воспроизведены и задокументированы исходные проявления `R-01`, `R-03`, `R-04`, `R-05`, `R-06` и пробелы `R-02`, `R-07`.

### 2. Точечные исправления (`R-01` — `R-07`)
- `R-01`: введён `_require_positive_money` в `finance_math.py` и пост-квантовательная проверка `> 0.00` в `SkuDemandInput` / `calculate_price_multiplier` (`demand_engine.py`); субкопеечные `0.001`/`0.004` отклоняются, `0.005`/`0.009`/`10.004`/`10.005`/`10.006` гарантируют `qty * unit_price == total`.
- `R-02`: в `test_domain_properties.py` оракул заменён на независимую рациональную арифметику `fractions.Fraction`, добавлены отдельные аккумуляторы реализации (`impl_purchases`, `impl_cogs`, `impl_spoilage`) и операции `BUY`/`SELL`/`SELL_SPLIT_CHECK`/`SPOIL`/`FULL_DEPLETE`/`WITHDRAW`.
- `R-03`: арифметика в `progression_rules.py` обёрнута в `decimal_context()`; добавлены тесты под `prec=2`, `prec=4`, `ROUND_FLOOR`, `Inexact`/`Rounded` traps.
- `R-04`: `InventoryPosition` при `quantity > 0` отклоняет нулевые `cost_pool_value` и `carrying_value`.
- `R-05`: выделен общий `_safe_display_price_ratio` в `demand_engine.py`, устраняющий переполнение для невыставленных SKU с экстремальным отношением цены.
- `R-06`: `evaluate_game_outcome` отклоняет противоречивое состояние `total_owner_wealth < business_equity`.
- `R-07`: зафиксированы явные golden-константы для SHA-256, шума спроса и корзин; исправлено имя миграции в `M1_3B_IMPLEMENTATION_REPORT.md`, описание `basket_generator.py:104` в `M1_3B_COVERAGE_REPORT.md` и статусы `ACCEPTED (v1.2.2 FROZEN)` в `M1_3A_ADR_REGISTER.md`.

### 3. Верификация и фиксация
- Coverage gate (`DATABASE_URL=`): **89 passed, 0 failed**, **99.59% combined** (`99.77%` stmts, `98.99%` branches; `finance_math.py` и `progression_rules.py` — по `100.00%`).
- Полная регрессия Pytest (включая 6 PG-интеграционных тестов): **95 passed, 0 failed** (`4.51s`); `alembic check` (`0` drift), `architecture/SHA256SUMS.txt` (`9/9 OK`), volume `fullstack500_pgdata` не затронут.
- Выполнен Secrets & PII Audit (`0` нарушений), создан коммит `fix(m1.3c): close independent domain audit warnings` и собран верифицированный архив `FULLSTACK-500-M1.3C-REVIEW.zip`.
