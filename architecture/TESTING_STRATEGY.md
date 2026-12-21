# FULLSTACK-500 — Testing Strategy & Quality Gates (v1.2.2 — FROZEN)

> **Контракт тестирования (`v1.2.2`, `ADR-07`):** стратегия обновлена по результатам независимого аудита M1 (`M1-F09`, `M1-F15`, `M1-F16`). Все новые требования M1.3B ниже фиксируют обязательный критерий повторной приёмки M1 перед разблокировкой M2.

---

## 1. Зафиксированный стек тестирования и CI-гейты (`STATUS: PLANNED`)

| Уровень | Инструменты | SLA | Этап | Что проверяет |
|---|---|---|---|---|
| **1. Unit Tests** | **Pytest** (+ Vitest для TS-утилит) | `< 2 сек` | `M1 / M3` | MWAC COGS, `safe_withdrawable_amount`, адаптивный спрос, `basket_generator`, сброс адаптации |
| **2. Property-Based** | **Pytest** + **Hypothesis** | `< 10 сек` | `M1` | Монотонность спроса по цене, границы коэффициентов, нулевая погрешность `Decimal`, сохранность корзин |
| **3. Integration (PG + API)** | **Pytest** + FastAPI `TestClient` + **PostgreSQL 16** | `< 25 сек` | `M2` | ACID, `FOR UPDATE`, 8 инвариантов БД, `ON DELETE RESTRICT` + append-only триггер, soft-archive, Owner Wallet (`RESERVE_VIOLATION`), Bulk Simulation 7d, RFC 7807, Search & Reconciliation |
| **4. E2E & Responsive** | **Playwright** + 35-day Balance Bot | `< 60 сек` | `M2 / M5` | Полные пользовательские сценарии + проверка на `1440×900`, `1024×768`, `390×844` + генерация скриншотов |
| **5. UI & Security Gates** | `unslop-anything` + Повторная визуальная проверка + `gitleaks` | Gate | `M4 / M5` | Визуальное качество игровой среды на 3 разрешениях + отсутствие секретов и PII |

**Целевые пороги и стандартная метрика покрытия (`ADR-07`):**
- **Домен (`backend/app/domain/`):** стандартное измерение через `pytest-cov` (`coverage.py`) командой `pytest --cov=app.domain --cov-branch --cov-report=term-missing --cov-fail-under=95 tests/unit tests/property` — **минимум `>= 95%` statement/line coverage** (с публикацией branch coverage в отчёте).
- **Сервисы и API (`M2`):** `services/ + api/ >= 80%`, нулевые ошибки `ruff`, `mypy`, `tsc --noEmit`, `eslint`.

### 1.1 Обязательные регрессионные сценарии и Property-Based последовательности (`M1.3B`, `ADR-07`)
1. Смешанные закупочные цены (`1×25.00 + 1×23.75 = 48.75`, `1×25 + 199×23.75`, `1×25 + 599×23.75`).
2. Частичное выбытие запасов с сохранением точной `carrying_value`.
3. Независимость COGS от разбиения эквивалентных продаж на разные корзины (`2` сразу vs `1+1`, включая частичную продажу 2 из 3 ед.).
4. Повторные закупки после частичных продаж (cost-pool rebasing).
5. Порча при дробном MWAC и смешанные операции «продажа → порча».
6. Полное выбытие запаса (`quantity=0`, `carrying_value=0.00`, `cost_pool_qty=0`, `cost_pool_value=0.00`, `avg_unit_cost=0.0000`).
7. Длительное сохранение финансовой стоимости (100+ циклов смешанных операций, нулевой дрейф `0.00`).
8. Изъятия владельца (резерв, независимость `net_profit`, тождества капитала).
9. Минимально допустимые цены (`0.01`, `0.02`, `0.03` для всех 12 SKU каталога без `ZeroDivisionError`).
10. Точные ценовые пороги (`1.05`, `1.20`, `1.25`, `1.80` на границе и `±0.01 ₽`).
11. Контролируемое отклонение дублирующихся SKU (`ValueError`) в `demand_engine`, `basket_generator`, `reset_adaptive_state`.
12. Консервация спроса после перетока (`Primary demand = Actual sales + Final lost demand`).
13. Достоверные сигналы объяснения перетока (включая случай `primary_demand == 0`, без хардкода `1.2000`).
14. Ценовой штраф репутации при обнулении спроса отсечкой `> 1.80`.
15. Нулевые корзины и нулевые реакции для невыставленных SKU (`is_listed = False`).
16. Пределы `NUMERIC(14,2)` и `NUMERIC(14,4)` (границы и переполнение на `0.01` / `0.0001`).
17. Независимость доменных вычислений от внешнего `Decimal` context (`prec = 6`, чужой `rounding`, traps).
18. Фиксированные Known-Answer Vectors (KAV) для SHA-256 PRNG (`digest`, `noise`, `demand`, `baskets`) и отклонение противоречивых агрегатов прогрессии (`active_stores_count=0, has_tier2_store=True`).
19. **Stateful/Sequence Hypothesis-тесты** над произвольными последовательностями закупок по разным ценам, продаж произвольными корзинами, порчи и повторных пополнений с проверкой `Opening + Purchases == Closing + COGS + Spoilage` после каждого шага и обоих балансовых тождеств после каждого дня.
20. **35-дневный Balance Bot** сохраняется обязательным требованием этапа **M2**.

---

## 2. Реестр запланированных тест-кейсов (`STATUS: PLANNED`)

### 2.1 База данных, Append-Only и Soft-Archive
- **`T-DB-01` (Append-Only Immutability):** попытка `UPDATE` или `DELETE` в любой из 7 append-only таблиц блокируется триггером PostgreSQL; попытка физического `DELETE` строки `game_sessions` или `stores` с историей блокируется `ON DELETE RESTRICT`.
- **`T-DB-02` (Soft-Archive):** `DELETE /api/v1/games/{id}` устанавливает `status='ARCHIVED'` и `archived_at IS NOT NULL`, сохраняет все 7 исторических журналов; последующая мутация в архивной игре возвращает `409 GAME_NOT_ACTIVE`.

### 2.2 Финансы, MWAC и Owner Wallet (`REQ-01`, `REQ-04`)
- **`T-FIN-01..04`:** `Business Cash Conservation`, `No Float Drift` (`Decimal`), `Pooled Treasury Report Split` (`business_cash_end/owner_wallet_end IS NULL` на уровне магазина), `RFC 7807` (`application/problem+json`), `Idempotency-Key` и `FOR UPDATE` concurrency race.
- **`T-COGS-01..03`:** MWAC при смене цены поставщика, обнуление хвоста при `qty == 0`, неденежное списание порчи (`0` записей в `ledger_entries`).
- **`T-OWN-01` (Owner Wallet Atomic Draw & Invariants):** изъятие `W <= safe_withdrawable_amount` атомарно обновляет `business_cash_balance` и `owner_wallet_balance`, создаёт парные `business_operations` + `ledger_entries(OWNER_WITHDRAWAL)` + `owner_wallet_transactions`; **`net_profit` не уменьшается**; выполняются тождества `BusinessEquity` и `TotalOwnerWealth`.
- **`T-OWN-02` (Unified Reserve & Overdraft Enforcement):** `amount <= 0` → `400 VALIDATION_ERROR`; `amount > business_cash_balance` → `422 INSUFFICIENT_FUNDS`; `business_cash_balance >= amount > safe_withdrawable_amount` → **`422 RESERVE_VIOLATION`**; после снижения `min_cash_reserve` через `PATCH /games/{id}` то же изъятие проходит успешно.
- **`T-OWN-03` (Append-Only & Idempotency):** повторный `Idempotency-Key` возвращает исходный ответ без двойного списания; `GET /owner-wallet/transactions` неизменяем.

### 2.3 Bulk Simulation («Симуляция 7 дней» — `REQ-06`)
- **`T-BULK-01` (Real PostgreSQL Persistence & Pass Threshold):** в базовом сценарии (1 Ларёк, 6 SKU, активная автозакупка) `POST /simulate {days: 7}` реально записывает `>= 100` строк `business_operations` (`SALE`, `OPEX`, `AUTO_PURCHASE`/`SPOILAGE`), `COUNT(*) == operations_created.total`, и `/audit/reconciliation` возвращает `MATCH`.
- **`T-BULK-02` (Equivalence to 7× Single Day):** при одинаковом `rng_seed` прогон `POST /simulate {days: 7}` даёт идентичный результат 7 вызовам `POST /advance-day`.
- **`T-BULK-03` (Early Stop on Bankruptcy/Victory):** досрочная остановка с `stopped_early = true` и консистентной фиксацией пройденных дней.

### 2.4 Поиск, Фильтрация, Автоматизация, Адаптация, Прогрессия и Сохранение
- **`T-AUD-01..03`:** поиск/фильтры товаров (`GET /stores/{id}/inventory`), фильтры и связи операций (`GET /operations`, `GET /operations/{id}`, Инвариант #5), автоматическая сверка (`GET /audit/reconciliation` → `MATCH`, `delta = "0.00"`).
- **`T-AUTO-01..02`:** срабатывание `AUTO_PURCHASE` после OpEx/порчи, соблюдение `min_cash_reserve` и `storage_capacity`, логирование `PARTIAL`/`SKIPPED` с причиной в `daily_events`.
- **`T-DEM-01..04`:** детерминизм, монотонность по цене (`Hypothesis`), отсечка `r > 1.80`, переток `<= 20%`, сохранность корзин (`SUM(baskets) == sold_qty`).
- **`T-DEM-06..08`:** `demand-reset` сбрасывает `demand_index=1.0`, `perceived_ref_price=base_market_price`, `reputation=50.0`, пишет в `demand_reset_logs` и **не меняет** прошлые операции и метрики.
- **`T-PROG-01..02`:** апгрейд `Ларёк -> Магазин`, открытие 2-й и 3-й точек, `WON` / `BANKRUPT`.
- **`T-PERSIST-01`:** сохранение прогресса после перезапуска сервера/БД.

---

## 3. Запланированные Playwright E2E, Responsive (3 разрешения) и Quality Gates (`STATUS: PLANNED`)

1. **`E2E-01` (Visual Scene & Core Loop — `1440×900`):** старт → сцена Ларька (6 полок) → закупка (анимация поставки) → цена → `+1 День` (анимация покупателей/кассы) → проверка баланса и остатков.
2. **`E2E-02` (Owner Wallet & Reserve Consistency):** попытка вывода сверх `safe_withdrawable_amount` (блокировка UI / `422 RESERVE_VIOLATION`) → валидный вывод → обновление обоих балансов в HUD → `NetProfit` не изменился → запись в истории.
3. **`E2E-03` (7-Day Bulk Simulation + Search & Audit):** автозакупка → «Симуляция 7 дней» → переход в Журнал операций → фильтры по типу/магазину/дням, поиск товара, раскрытие связей «Деньги ↔ Склад» → `MATCH (0.00 ₽)`.
4. **`E2E-04` (Demand Reset + Expansion + Reload Persistence):** сброс адаптации → апгрейд `Ларёк -> Магазин` (смена сцены на 12 полок) → `page.reload()` → сохранность состояния.
5. **`E2E-05` (Responsive Verification — `1440×900`, `1024×768`, `390×844`):** автоматическая проверка отсутствия горизонтального overflow (`scrollWidth <= clientWidth`), доступности всех ключевых кнопок (`+1 День`, `7 дн.`, `Забрать`, фильтры, сброс адаптации), структурной адаптации сцены (2 колонки полок + Bottom Sheet на `390×844`, карточки операций вместо обрезанной таблицы) и сохранение скриншотов в `docs/screenshots/`.
6. **`E2E-06` (Backend Balance Bot — `M2`):** 35-дневный прогон подтверждает достижимость победы (`WON`).
7. **UI Quality Gate (`unslop-anything` + Повторная визуальная проверка — `M4/M5`):** Проход 1 по 3 разрешениям → правки → Проход 2 (свежие скриншоты + повторный аудит).
8. **Secrets & PII Hygiene Gate (`M5`):** `gitleaks` / аудит кода, `git log`, `docs/ai-history/` и скриншотов.
