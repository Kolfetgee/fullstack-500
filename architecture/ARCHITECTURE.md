# FULLSTACK-500 — System Architecture & Technical Design (v1.2.2 — FROZEN)

**Проект:** Store Simulator — «От ларька до торговой сети» (`FULLSTACK-500`)  
**Фаза:** M1.3A — Architecture Amendment `v1.2.2` (`FROZEN` · `OWNER ACCEPTED`)  
**Версия:** `v1.2.2`  
**Дата:** 2026-12-18  
**Целевая локальная среда Maker (`Antigravity Local`):** Windows 10 Pro / WSL2 Ubuntu 24.04.5 · Python 3.12.3 · Node.js 22.24.0 · npm 10.9.9 · Docker Engine 29.9.3 · Docker Compose 5.7.1 · `~/Projects/fullstack-500`

---

## 1. Архитектурные цели и принципы (Зафиксированный MVP)

1. **Полное соответствие заданию работодателя (`05_ОТ_ЛАРЬКА_ДО_СЕТИ.md`):** работающий экономический игровой прототип от ларька к магазину и торговой сети на 100% бесплатном локальном стеке, с прозрачной экономикой, автоматизацией, адаптацией + сбросом, сквозным аудитом, генерацией большого объёма операций и полноценной визуальной игровой средой.
2. **Lean Modular Monolith:** FastAPI (Python 3.12) + PostgreSQL 16 + React 19 / TypeScript / Vite в Docker Compose (3 контейнера). Никаких платных API, микросервисов, Redis или очередей.
3. **Неприкосновенность истории (Strict Append-Only & Soft-Archive):** 7 исторических таблиц (`business_operations`, `ledger_entries`, `owner_wallet_transactions`, `inventory_movements`, `demand_reset_logs`, `daily_financial_reports`, `daily_product_metrics`) защищены `ON DELETE RESTRICT` и DB-триггером запрета `UPDATE`/`DELETE`. Архивация игры выполняется исключительно через `status = 'ARCHIVED'` и `archived_at = now()`.
4. **Единые финансовые правила на Backend и UI:**
   - деньги бизнеса (`business_cash_balance`) и личный кошелёк владельца (`owner_wallet_balance`) строго разделены;
   - `min_cash_reserve` одинаково защищает и автозакупки, и изъятие владельца (`safe_withdrawable_amount = max(0, business_cash_balance - min_cash_reserve)`);
   - изъятие владельца не уменьшает операционную прибыль (`net_profit`).
5. **Объяснимость для игрока:** UI явно показывает условия перехода между этапами (`Ларёк -> Магазин -> Торговая сеть`), новые возможности после расширения, состав расходов и формулу расчёта результата за период, а также факт и результат каждого срабатывания автоматизации.

---

## 2. Зафиксированный технологический стек (100% Free & Open Source)

| Слой | Зафиксированная технология | Роль |
|---|---|---|
| **Backend** | **FastAPI** (Python 3.12) + Pydantic v2 + SQLAlchemy 2.0 (sync, `psycopg` v3) + Alembic | REST API (29 эндпоинтов), RFC 7807 ошибки, `decimal.Decimal` финансы, ACID-транзакции и миграции |
| **Database** | **PostgreSQL 16** Alpine | Ровно 17 физических таблиц, `NUMERIC(14,2/4)`, `ON DELETE RESTRICT`, `CHECK`, `JSONB`, индексы |
| **Frontend** | **React 19** + **TypeScript** + Vite + Tailwind CSS + TanStack Query v5 + Recharts | Game-First SPA, адаптивная 2D-сцена (SVG/Canvas + CSS/Framer Motion), аудит и графики |
| **Testing** | **Pytest** + **Hypothesis** + **Playwright** (+ Vitest для TS-утилит) | Unit, Property-Based, PostgreSQL Integration, E2E и скриншоты 3 разрешений |
| **Packaging** | **Docker Compose** (`db`, `backend`, `frontend`) | Воспроизводимый локальный запуск одной командой, 0 платных сервисов |

---

## 3. Контейнерная и модульная архитектура

```mermaid
flowchart TB
    Player["Игрок / Проверяющий<br/>Desktop 1440×900 · Tablet 1024×768 · Mobile 390×844"]
    subgraph Docker["Docker Compose (localhost / WSL2)"]
        FE["Frontend SPA (React 19 + TypeScript + Vite)<br/>Responsive 2D Store Scene + HUD + Audit & Finance<br/>:5173 / :3000"]
        BE["Backend Modular Monolith (FastAPI / Python 3.12)<br/>Simulation · Finance · Owner Wallet · Demand · Audit<br/>:8000"]
        DB[("PostgreSQL 16 (17 Physical Tables)<br/>ON DELETE RESTRICT · 7 Append-Only Journals<br/>:5432")]
    end

    Player -->|Interact & Watch Scene| FE
    FE -->|REST /api/v1/* + X-Player-Token + Idempotency-Key| BE
    BE -->|ACID TX + SELECT FOR UPDATE| DB
```

### Модули Backend (`backend/app/`)
- **`domain/` (чистые детерминированные функции без БД и HTTP):**
  - `finance_math.py` — авторитетная балансовая стоимость `carrying_value`, кумулятивное распределение COGS/порчи по стабильному пулу стоимости (`ADR-01..03`), кэшированный MWAC, `q2`/`q4` в `localcontext(prec=28)` с контролем пределов `NUMERIC(14,2)/(14,4)`, `safe_withdrawable_amount`, балансовые тождества с нулевым допуском `0.00`;
  - `demand_engine.py` — 8-факторный адаптивный спрос с точными сравнениями ценовых порогов до округления (`ADR-04`), консервация спроса (`Primary demand = Actual sales + Final lost demand`, `ADR-05`), 20% переток при дефиците, честные сигналы объяснимости, штраф репутации при ценовой отсечке и запрет дубликатов SKU (`ADR-06`);
  - `basket_generator.py` — детерминированная генерация дискретных корзин покупателей (`Покупатель #1..#N`) с запретом дубликатов SKU и подавлением реакций на невыставленные товары;
  - `prng.py` — детерминированный `SHA-256` PRNG (`seed + day + store + sku/visit`) с документированным length-prefixed кодированием, фиксированными типами внутренних пространств имён и Known-Answer Vectors (`ADR-06`);
  - `progression_rules.py` — правила апгрейда `Ларёк -> Магазин`, открытия 2-й/3-й точек, сетевых скидок и исходов `WON`/`BANKRUPT` с валидацией непротиворечивости агрегатов (`ADR-06`).
- **`services/` (транзакционные оркестраторы):**
  - `game_service.py` — создание, загрузка, настройки (`min_cash_reserve`), мягкая архивация (`ARCHIVED`);
  - `procurement_service.py` — ручные закупки и сетевые автозакупки с явным логированием результатов и отказов;
  - `owner_wallet_service.py` — атомарные изъятия с проверкой `0 < amount <= safe_withdrawable_amount`;
  - `day_simulation_service.py` — единая функция 1 дня `execute_single_day_in_tx()` и цикл многодневной симуляции `simulate_days()`;
  - `demand_reset_service.py` — сброс адаптации с сохранением снимка «до» в `demand_reset_logs` и сохранностью прошлых операций;
  - `progression_service.py` — апгрейд `Ларёк -> Магазин` и открытие 2-й/3-й точек сети;
  - `audit_service.py` — поиск товаров, фильтрация `business_operations` с раскрытием связей и `/audit/reconciliation`.

---

## 4. Визуальная игровая среда и адаптивность (`Responsive Frontend` — §6)

Интерфейс является **полноценной игровой средой**, а не набором административных таблиц. Все основные игровые функции (сцена магазина, цены, закупка, автозакупка, `+1 День`, «Симуляция 7 дней», изъятие в кошелёк, сброс адаптации, развитие сети, поиск и сверка операций) доступны на всех трёх контрольных разрешениях.

### 4.1 Визуальные элементы и анимации (100% бесплатные веб-технологии: SVG + Canvas + CSS/Framer Motion)
- **Сцена магазина (`StoreSceneCanvas`):** два визуальных состояния интерьера — **Ларёк** (компактный павильон, 6 полок, окно выдачи) и **Магазин** (просторный торговый зал, 12 полок, кассовый узел, вывеска), плюс селектор точек торговой сети.
- **Полки и товары (`ShelfSlot`):** SVG-спрайты товаров (`products.icon_key`), цветовой индикатор заполнения (`>30%` зелёный, `1–30%` янтарный, `0%` пустой красный контур), ценник, бейдж `AUTO`; клик/тап открывает быстрое управление товаром.
- **Покупатели (`CustomerActor`):** анимированное движение по маршруту «вход → полка → реакция (`+₽` покупка / `₽!` дорого / `∅` нет товара) → касса → выход» по реальным данным `scene_replay`.
- **События поставок (`DeliveryEventAnimation`):** анимация подвоза коробок/фургона у зоны разгрузки и пополнение полок (`+N ед.`) при ручной и автоматической закупке.
- **Финансовые и системные эффекты (`FloatingFX`):** всплывающая выручка на кассе, перевод купюр из «Баланса бизнеса» в «Кошелёк владельца», маркер списания порчи, визуальная трансформация здания при апгрейде.

### 4.2 Адаптивные брейкпоинты (структурная адаптация, НЕ пропорциональное уменьшение!)

| Разрешение | Брейкпоинт | Компоновка экрана и адаптация игровой сцены | Доступность таблиц и действий |
|---|---|---|---|
| **Desktop (`1440×900`)** | `>= 1280px` | **Двухколоночная Game-First компоновка:** 65% широкая 2D-сцена магазина (сетка полок `3×2` для Ларька / `4×3` для Магазина, горизонтальный проход покупателей и зона разгрузки сбоку) + 35% правая панель вкладок `[Полки] [Закупка/Авто] [События]`. Однострочный Top HUD со всеми KPI и кнопками действий. | Полные таблицы операций, остатков и P&L со всеми колонками, инлайн-фильтрами и раскрывающейся панелью связей «Деньги ↔ Склад». |
| **Tablet (`1024×768`)** | `768px..1279px` | **Компактная двухпанельная / стековая компоновка:** двухстрочный Top HUD (балансы + кнопки `+1 День` / `7 дн.`). Сцена адаптирует `viewBox` в пропорцию `60%` ширины (полки `3×2` / `3×4`), боковая панель (`40%`) сворачивается в slide-over Drawer при переходе на аналитику. | Таблицы аудита используют закреплённую первую колонку (Дата/Тип) и горизонтальную прокрутку вторичных колонок; карточки прогрессии в 2 столбца. |
| **Mobile (`390×844`)** | `< 768px` | **Структурная мобильная перекомпоновка сцены (без мелкого скейлинга!):** компактный верхний HUD (Баланс бизнеса, Кошелёк, День); сцена перестраивает интерьер **вертикально** — полки располагаются в **2 крупные колонки** с tap-зонами `>= 44×44 px`, зона входа покупателей сверху и касса снизу; управление полкой/ценой/автозакупкой открывается в **Bottom Sheet**; закреплённая нижняя панель действий (`+1 День`, `7 дн.`, `Кошелёк`, навигация). | Таблицы товаров и операций автоматически переключаются в **режим читаемых карточек** (тип, магазин, сумма, дельта остатка, кнопка «Связи операции»); поиск, фильтры (в коллапсируемой панели) и баннер сверки полностью доступны одной рукой. |

---

## 5. Сквозные бизнес-процессы (v1.2.2)

1. **Старт без барьера регистрации и сохранение прогресса:** `POST /api/v1/session/init` выдаёт `player_token` (в `localStorage`). Все операции фиксируются в PostgreSQL сразу; перезагрузка страницы (`F5`) и перезапуск Docker полностью сохраняют состояние. Архивация игры (`DELETE /api/v1/games/{game_id}`) выполняет soft-archive (`status = 'ARCHIVED'`, `archived_at = now()`) без удаления истории.
2. **Ручная закупка:** проверка `business_cash_balance >= total_cost` (иначе RFC 7807 `422 INSUFFICIENT_FUNDS` с объяснением) и `storage_used + buy_qty <= storage_capacity`; пересчёт MWAC; запись `business_operations(PURCHASE)` + `purchase_orders` + `ledger_entries` + `inventory_movements`.
3. **Изъятие личных средств владельца (`Owner Wallet`):** `POST /api/v1/games/{game_id}/owner-wallet/withdraw` проверяет `0 < amount <= safe_withdrawable_amount` (единое правило для Backend и UI; при нарушении резерва — `422 RESERVE_VIOLATION`, при нехватке кэша — `422 INSUFFICIENT_FUNDS`). Атомарно обновляет `business_cash_balance`, `owner_wallet_balance` и пишет `business_operations` + `ledger_entries(OWNER_WITHDRAWAL)` + `owner_wallet_transactions`. Не уменьшает `net_profit`.
4. **Один игровой день (`advance-day`) и Массовая симуляция (`simulate`, «Симуляция 7 дней»):** обе команды вызывают единый движок `execute_single_day_in_tx()`: расчёт адаптивного спроса → 20% переток → генерация дискретных чеков покупателей (`basket_generator`) → реальная запись `SALE` операций, `ledger_entries` и `inventory_movements` → неденежное списание порчи (`SPOILAGE`) → списание OpEx (`RENT`, `SALARY`, `UTILITY`) → обновление параметров адаптации → сетевые автозакупки (`AUTO_PURCHASE` в пределах `business_cash_balance - min_cash_reserve` с логированием результатов и пропусков) → запись `daily_financial_reports` и `daily_product_metrics` → проверка `WON`/`BANKRUPT`.
5. **Сброс адаптации спроса (`demand-reset`):** возвращает `demand_index -> 1.0000`, `perceived_ref_price -> products.base_market_price`, `consecutive_stockout_days -> 0`, `reputation -> 50.00` (опционально), пишет аудит в `demand_reset_logs` и **никогда не меняет проведённые операции и прошлые метрики**.
6. **Развитие бизнеса (`Ларёк -> Магазин -> Торговая сеть`):** экран развития явно показывает текущие показатели, требования перехода и открываемые возможности (полки `6 -> 12`, склад `200 -> 600`, трафик `1.0x -> 2.2x`, оптовая скидка `5%`, открытие 2-й и 3-й точек с сетевой скидкой `+3%`/`+5%`).
7. **Поиск, фильтрация и сверка:** поиск товаров (`q`, `category`, `stock_status`, `auto_restock`), фильтрация `business_operations` (`type`, `store_id`, `day_from/to`, `product_id`, `category`, `q`), просмотр связанных денежных и складских проводок по `operation_id` и автоматическая сверка `/audit/reconciliation`.

---

## 6. Структура проекта и состав финальной сдачи

Финальная поставка включает `README.md`, `docs/ai-history/` и `docs/screenshots/` (скриншоты для `1440×900`, `1024×768`, `390×844`):

```text
fullstack-500/
├── docker-compose.yml              # 3 сервиса: db (PG 16), backend (FastAPI), frontend (React 19/Vite)
├── .env.example
├── Makefile                        # up, down, migrate, test, lint, security-check
├── README.md                       # Запуск, тестирование, логика финансов/спроса, ограничения MVP
├── architecture/                   # Замороженный пакет проектной документации (v1.2.1)
├── docs/
│   ├── ai-history/                 # Хронология диалогов, использованные модели, аудит решений (без секретов/PII)
│   └── screenshots/                # Скриншоты финального UI: desktop-1440x900, tablet-1024x768, mobile-390x844
├── backend/
│   ├── alembic/versions/           # Миграции ровно 17 физических таблиц + trigger защиты append-only + seed
│   ├── app/                        # core/, models/, schemas/, domain/, services/, api/v1/
│   └── tests/                      # unit/, property/, integration/, e2e_sim/ (STATUS: PLANNED)
└── frontend/
    ├── src/                        # api/, scene/ (StoreSceneCanvas, ShelfSlot, CustomerActor, DeliveryVan), components/, pages/
    └── e2e/                        # Playwright E2E + responsive visual screenshots (STATUS: PLANNED)
```
