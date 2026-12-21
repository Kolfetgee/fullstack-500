# FULLSTACK-500 — MVP Plan, Deliverables, Risks & Effort (v1.2.2 — FROZEN)

**Maker (реализация):** `Antigravity Local` (`~/Projects/fullstack-500`)  
**Checker (независимое ревью):** `Antigravity Cloud`  
**Статус:** `ARCHITECTURE v1.2.2 FROZEN — OWNER ACCEPTED (M2 BLOCKED UNTIL M1.3B ACCEPT)`  
**Примечание:** M0/M0.1/M0.2 приняты; по итогам независимого аудита M1 (`REJECT`) добавлен корректирующий цикл **M1.3A** (архитектурная поправка v1.2.2) → **M1.3B** (исправление домена, тесты и повторный аудит M1).

---

## 1. Окончательное разделение MVP vs Post-MVP (Заморожено)

### Замороженный MVP (`IN SCOPE — v1.2.1`)
- **Стек:** FastAPI (Python 3.12), PostgreSQL 16 (ровно 17 физических таблиц), React 19, TypeScript, Vite, Tailwind CSS, TanStack Query, Recharts, Docker Compose, Pytest, Hypothesis, Playwright.
- **Функциональность:**
  1. Мгновенный локальный старт (`POST /session/init`, без барьера регистрации), непрерывное ACID-сохранение в PostgreSQL, слоты игр и soft-archive (`ARCHIVED`).
  2. Товары (12 SKU), ручные закупки с объяснением при нехватке денег, дискретные чеки покупателей, MWAC COGS, порча (неденежная), OpEx.
  3. Раздельные балансы: `business_cash_balance`, `owner_wallet_balance`, единый `min_cash_reserve` и единое правило `safe_withdrawable_amount` (Backend == UI), append-only история изъятий без уменьшения `net_profit`.
  4. Развитие бизнеса: `Ларёк (T1, 6 SKU, 200 ед.) -> Магазин (T2, 12 SKU, 600 ед.) -> Торговая сеть (2–3 точки)` с явным отображением условий и новых возможностей.
  5. Сетевая автозакупка при низком остатке с логированием срабатываний и причин пропусков.
  6. 8-факторный адаптивный спрос + сохранение параметров + сброс адаптации (`demand-reset` + `demand_reset_logs`) без изменения проведённых операций.
  7. Массовая генерация операций («Симуляция 7 дней», `POST /simulate`) через реальный движок с сохранением всех операций в PostgreSQL.
  8. Поиск товаров, фильтрация операций (`business_operations`), раскрытие связей «Деньги ↔ Склад» и автоматическая сверка `/audit/reconciliation`.
  9. Визуальная 2D-игровая среда (`StoreSceneCanvas`: полки, товары, покупатели, поставки, анимации) с адаптацией под **Desktop (`1440×900`)**, **Tablet (`1024×768`)** и **Mobile (`390×844`)**.
  10. Финальная сдача по требованиям работодателя: репозиторий, **скриншоты (`docs/screenshots/`, 3 разрешения)**, подробный `README.md` (запуск, тестирование, логика расчётов и ограничения), `docs/ai-history/`, прохождение `unslop-anything` (+ повторная визуальная проверка) и Secrets/PII Gate.

### Вынесено в Post-MVP (`DEFERRED — без новых подсистем в MVP`)
- Полноценная JWT-регистрация / email+password (`users`).
- Уровни магазинов `T3` (Супермаркет) и `T4` (Флагман).
- Система оборудования (`equipment_types`, `store_equipment`).
- Межмагазинные перемещения (`store_transfers`, `store_transfer_items`).
- Именованные снапшоты `Clone-on-Restore` (`game_snapshots`).
- Случайные рыночные события (`market_events`), `bulk-pricing`, автоход 1x/2x, банковские кредиты, партийный FIFO, WebSockets, Redis.

---

## 2. Поэтапный план реализации (M0–M5)

- **M0 — Инфраструктура и PostgreSQL (17 таблиц + триггер append-only + seed):** Docker Compose (`db`, `backend`, `frontend`), Alembic-миграции со всеми `ON DELETE RESTRICT`, триггером защиты 7 append-only таблиц и сидированием каталога, `GET /health`.
- **M1 — Чистое доменное ядро:** `finance_math` (`carrying_value`, кумулятивный пул COGS, `safe_withdrawable_amount`, инварианты), `demand_engine`, `basket_generator`, `prng`, `progression_rules` + Unit & Hypothesis тесты (`>= 95%` coverage по `pytest-cov`).
  - **M1.3A (Architecture Amendment v1.2.2):** устранение противоречия `M1-F01` и формализация `ADR-01..07` без изменения исходного кода и миграций.
  - **M1.3B (Domain Remediation & Re-Audit):** реализация `ADR-01..07` в `backend/app/domain/`, стандартное покрытие `>= 95%`, 18 обязательных регрессионных сценариев, повторный аудит Cloud.
- **M2 — Сервисы, инкрементальная миграция `store_inventory` (3 столбца ADR-01/02), 29 REST-эндпоинтов (RFC 7807), Bulk Simulation 7d & PG Integration Tests:** все сервисы, `RESERVE_VIOLATION`, soft-archive, `POST /simulate`, `demand-reset`, `GET /operations`, `GET /audit/reconciliation` (6 проверок с допуском `0.00`), прогон всех инвариантов БД + 35-дневный Balance Bot.
- **M3 — Visual Game Environment + Responsive Core Loop (`1440` / `1024` / `390`):** `StoreSceneCanvas` (структурная адаптация сцены для Desktop/Tablet/Mobile), HUD, «Забрать в кошелёк», `+1 День`, «Симуляция 7 дней», полки/цены/автозакупка.
- **M4 — Finance & Wallet UI, Search & Audit UI, Expansion, Demand Reset + `unslop-anything` Проход 1:** `FinanceWalletPage` (с пояснением формулы прибыли и отдельной строкой изъятий), `AuditLedgerPage` (таблицы на Desktop/Tablet + карточки на Mobile + сверка), `ExpansionPage` (условия перехода и выгоды), первичный прогон `unslop-anything`.
- **M5 — UI-доводка, Повторная визуальная проверка (3 разрешения), Playwright E2E, Скриншоты, README, AI History, Secrets Gate и Ревью:** правки UI + повторный визуальный аудит, `E2E-01..05`, сохранение скриншотов в `docs/screenshots/`, финальный `README.md`, `docs/ai-history/`, `gitleaks`, независимое ревью Cloud.

---

## 3. Реестр рисков (Финальный)

| ID | Риск | Вер. / Влияние | Митигация |
|---|---|---|---|
| **R-01** | Деградация UX игровой сцены на Mobile `390×844` или Tablet `1024×768` | Средняя / Высокое | Структурная перекомпоновка (2 колонки полок + Bottom Sheet + карточки операций) + `E2E-05` + `unslop-anything` на 3 разрешениях |
| **R-02** | Медленная вставка операций при 7-дневной симуляции | Низкая / Среднее | Батчевая запись (`add_all`/`flush`) в одной транзакции PG; SLA `< 500 ms` |
| **R-03** | Двойное списание / повторный прогон `simulate` или `withdraw` | Высокая / Критическое | Обязательный `Idempotency-Key` + `expected_version` + `SELECT ... FOR UPDATE` + disable кнопки в UI |
| **R-04** | Расхождение расчётов между P&L, `ledger_entries` и `owner_wallet` | Низкая / Критическое | `Decimal`/`NUMERIC`, 8 инвариантов БД, триггер append-only, `/audit/reconciliation` |
| **R-05** | Утечка секретов или персональных данных в коде / `docs/ai-history/` / скриншотах | Средняя / Критическое | Secrets & PII Hygiene Gate (`gitleaks` + ручная проверка скриншотов и AI-логов) |

---

## 4. Итоговая оценка трудозатрат (`ESTIMATE`)

| Этап | Состав работ | Ручная разработка (1 Full-stack) | AI-ускоренная (`Antigravity Local` + `Cloud` Review) |
|---|---|---:|---:|
| **M0** | Каркас, Docker Compose, 17 таблиц PG (`ON DELETE RESTRICT` + триггер) + Seed | 5.5 ч | 2.0 ч |
| **M1** | Чистое доменное ядро + Unit & Hypothesis тесты | 10.0 ч | 3.0 ч |
| **M2** | Сервисы, 29 REST-эндпоинтов RFC 7807, Bulk Sim 7d, Audit, PG Integration + Bot | 16.5 ч | 5.5 ч |
| **M3** | Visual Game Scene + Responsive (`1440`/`1024`/`390`) + HUD + Core Loop | 19.5 ч | 6.5 ч |
| **M4** | Finance/Wallet UI, Search/Audit UI, Expansion, Demand Reset + `unslop-anything` Проход 1 | 11.5 ч | 4.0 ч |
| **M5** | UI-правки + Повторная проверка 3 разрешений + Playwright E2E + Скриншоты + README + AI History + Secrets Gate + Ревью | 9.5 ч | 4.0 ч |
| **Итого MVP (база)** | **Замороженный MVP v1.2.1** | **72.5 ч** | **25.0 ч** |
| **С буфером (+15–20%)** | **Реалистичный прогноз к планированию** | **83–87 ч (~11 раб. дней)** | **29–30 ч (~4–5 рабочих сессий)** |
