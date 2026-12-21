# FULLSTACK-500 — PostgreSQL Database Design & ER Diagram (v1.2.2 — FROZEN)

**СУБД:** PostgreSQL 16  
**Миграции:** Alembic  
**Окончательное количество физических таблиц MVP:** **ровно 17 физических таблиц** (единая схема во всех документах пакета).  
**Денежная точность и пределы (`ADR-03`):** `NUMERIC(14,2)` (`[-999999999999.99, 999999999999.99]`) для всех денежных сумм и `carrying_value`/`cost_pool_value`, `NUMERIC(14,4)` (`[-9999999999.9999, 9999999999.9999]`) для кэшированного MWAC `avg_unit_cost`, `NUMERIC(6,4)` для коэффициентов спроса. Типы `FLOAT` / `DOUBLE PRECISION` для финансов запрещены.  
**Защита истории от физического удаления:** все внешние ключи используют **`ON DELETE RESTRICT`** (каскадное физическое удаление исторических финансовых и складских записей **запрещено** на уровне DDL).

---

## 1. Окончательный реестр 17 физических таблиц MVP

| # | Таблица | Категория | Append-Only | Политика удаления / архивации |
|---:|---|---|---:|---|
| 1 | `game_sessions` | Корень агрегата / балансы | Нет | Только soft-archive (`status='ARCHIVED'`, `archived_at=now()`) |
| 2 | `store_tiers` | Справочник (Seed) | Справочник | Не удаляется (`ON DELETE RESTRICT`) |
| 3 | `location_templates` | Справочник (Seed) | Справочник | Не удаляется (`ON DELETE RESTRICT`) |
| 4 | `products` | Справочник (Seed) | Справочник | Не удаляется (`ON DELETE RESTRICT`) |
| 5 | `stores` | Операционная | Нет | Только soft-disable (`is_active=false`), без `DELETE` |
| 6 | `store_inventory` | Операционная | Нет | Только `is_listed=false`, без `DELETE` |
| 7 | `business_operations` | **Аудит операций** | **ДА** | Запрещён `UPDATE`/`DELETE` (триггер + `ON DELETE RESTRICT`) |
| 8 | `ledger_entries` | **Денежный журнал бизнеса** | **ДА** | Запрещён `UPDATE`/`DELETE` (триггер + `ON DELETE RESTRICT`) |
| 9 | `owner_wallet_transactions` | **Журнал кошелька владельца** | **ДА** | Запрещён `UPDATE`/`DELETE` (триггер + `ON DELETE RESTRICT`) |
| 10 | `inventory_movements` | **Журнал движений склада** | **ДА** | Запрещён `UPDATE`/`DELETE` (триггер + `ON DELETE RESTRICT`) |
| 11 | `purchase_orders` | Документ закупок | Иммутабельна после закрытия | `ON DELETE RESTRICT` |
| 12 | `purchase_order_items` | Строки закупок | Иммутабельна после закрытия | `ON DELETE RESTRICT` |
| 13 | `demand_reset_logs` | **Аудит сбросов адаптации** | **ДА** | Запрещён `UPDATE`/`DELETE` (триггер + `ON DELETE RESTRICT`) |
| 14 | `daily_financial_reports` | **Дневная P&L/Balance отчётность** | **ДА** | Запрещён `UPDATE`/`DELETE` (триггер + `ON DELETE RESTRICT`) |
| 15 | `daily_product_metrics` | **Дневные метрики спроса SKU** | **ДА** | Запрещён `UPDATE`/`DELETE` (триггер + `ON DELETE RESTRICT`) |
| 16 | `daily_events` | Лента игровых событий | Append-only по контракту | `ON DELETE RESTRICT` |
| 17 | `idempotency_records` | Защита повторных запросов | Технический журнал | `ON DELETE RESTRICT` (опциональная ротация по TTL > 30 дн. только для `ARCHIVED`) |

---

## 2. ER-диаграмма PostgreSQL (17 физических таблиц, Mermaid)

```mermaid
erDiagram
    game_sessions ||--o{ stores : owns
    game_sessions ||--o{ business_operations : logs
    game_sessions ||--o{ ledger_entries : tracks_business_cash
    game_sessions ||--o{ owner_wallet_transactions : tracks_owner_wallet
    game_sessions ||--o{ purchase_orders : places
    game_sessions ||--o{ demand_reset_logs : audits
    game_sessions ||--o{ daily_financial_reports : summarizes
    game_sessions ||--o{ daily_events : notifies
    game_sessions ||--o{ idempotency_records : guards

    store_tiers ||--o{ stores : defines_format
    location_templates ||--o{ stores : defines_district

    stores ||--o{ store_inventory : stocks
    stores ||--o{ business_operations : executes
    stores ||--o{ ledger_entries : attributes
    stores ||--o{ inventory_movements : moves_stock
    stores ||--o{ purchase_orders : receives
    stores ||--o{ demand_reset_logs : resets
    stores ||--o{ daily_financial_reports : reports_pnl
    stores ||--o{ daily_product_metrics : measures
    stores ||--o{ daily_events : scopes

    business_operations ||--o{ ledger_entries : links_cash
    business_operations ||--o| owner_wallet_transactions : links_wallet
    business_operations ||--o{ inventory_movements : links_stock
    business_operations ||--o| purchase_orders : links_po
    ledger_entries ||--o| owner_wallet_transactions : pairs_withdrawal

    products ||--o{ store_inventory : listed_as
    products ||--o{ inventory_movements : moves
    products ||--o{ purchase_order_items : ordered_in
    products ||--o{ daily_product_metrics : analyzed_in
    purchase_orders ||--|{ purchase_order_items : contains
```

---

## 3. Детальная спецификация таблиц, FK, ограничений и индексов

### 3.1 `game_sessions` (Таблица 1)
Корень агрегата и блокировок (`SELECT ... FOR UPDATE`).

| Столбец | Тип | Ограничения | Описание |
|---|---|---|---|
| `id` | `UUID` | `PK` | ID игровой сессии |
| `player_token` | `UUID` | `NOT NULL` | Локальный профиль владельца |
| `name` | `VARCHAR(120)` | `NOT NULL` | Название сети / сохранения |
| `currency_code` | `CHAR(3)` | `NOT NULL DEFAULT 'RUB'` | Код валюты |
| `status` | `VARCHAR(20)` | `NOT NULL CHECK (status IN ('ACTIVE','WON','BANKRUPT','ARCHIVED'))` | Статус |
| `current_day` | `INTEGER` | `NOT NULL DEFAULT 1 CHECK (current_day >= 1)` | Текущий день |
| `business_cash_balance` | `NUMERIC(14,2)` | `NOT NULL` | Единый денежный баланс бизнеса (`== SUM(ledger_entries.amount)`) |
| `owner_wallet_balance` | `NUMERIC(14,2)` | `NOT NULL DEFAULT 0.00 CHECK (owner_wallet_balance >= 0)` | Личный кошелёк владельца (`== SUM(owner_wallet_transactions.amount)`) |
| `min_cash_reserve` | `NUMERIC(14,2)` | `NOT NULL DEFAULT 10000.00 CHECK (min_cash_reserve >= 0)` | Единый защитный резерв (управляет автозакупкой и `safe_withdrawable_amount`) |
| `consecutive_negative_cash_days` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (consecutive_negative_cash_days >= 0)` | Дней подряд с `business_cash_balance < 0` |
| `consecutive_profitable_days` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (consecutive_profitable_days >= 0)` | Прибыльных дней подряд |
| `rng_seed` | `BIGINT` | `NOT NULL` | Seed детерминированного PRNG |
| `version` | `INTEGER` | `NOT NULL DEFAULT 1 CHECK (version >= 1)` | Версия оптимистичной блокировки |
| `archived_at` | `TIMESTAMPTZ` | `NULL` | Временная метка мягкой архивации |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | Создано |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | Обновлено |

- **Таблица CHECK:** `CHECK ((status = 'ARCHIVED' AND archived_at IS NOT NULL) OR (status <> 'ARCHIVED' AND archived_at IS NULL))`
- **Индексы:** `idx_game_sessions_player (player_token, updated_at DESC)`, `idx_game_sessions_active (player_token) WHERE status <> 'ARCHIVED'`.

### 3.2 Справочники (Таблицы 2–4)
- **2. `store_tiers`:** `tier SMALLINT PK CHECK (tier BETWEEN 1 AND 4)`, `code VARCHAR(32) UNIQUE NOT NULL`, `name VARCHAR(80) NOT NULL`, `upgrade_cost NUMERIC(14,2) CHECK >= 0`, `open_new_cost NUMERIC(14,2) CHECK >= 0`, `min_reputation_required NUMERIC(5,2) DEFAULT 0`, `min_day_required INT DEFAULT 1`, `storage_capacity INT CHECK > 0`, `max_sku_slots INT CHECK > 0`, `daily_rent NUMERIC(14,2) CHECK >= 0`, `daily_salary NUMERIC(14,2) CHECK >= 0`, `daily_utilities NUMERIC(14,2) CHECK >= 0`, `foot_traffic_mult NUMERIC(6,4) CHECK > 0`, `wholesale_discount_rate NUMERIC(5,4) CHECK (0 <= x < 0.5)`, `auto_restock_unlocked BOOL NOT NULL DEFAULT true`. *(MVP seed: `tier = 1` Ларёк, `tier = 2` Магазин).*
- **3. `location_templates`:** `id SERIAL PK`, `code VARCHAR(32) UNIQUE NOT NULL`, `name VARCHAR(80) NOT NULL`, `traffic_mult NUMERIC(6,4) CHECK > 0`, `rent_mult NUMERIC(6,4) CHECK > 0`, `price_sensitivity_mult NUMERIC(6,4) CHECK > 0 DEFAULT 1.0000`. *(MVP seed: 3 района).*
- **4. `products`:** `id SERIAL PK`, `sku_code VARCHAR(32) UNIQUE NOT NULL`, `name VARCHAR(100) NOT NULL`, `category VARCHAR(32) NOT NULL`, `min_store_tier SMALLINT NOT NULL REFERENCES store_tiers(tier) ON DELETE RESTRICT`, `base_purchase_price NUMERIC(14,2) CHECK > 0`, `base_market_price NUMERIC(14,2) CHECK > 0`, `base_daily_demand NUMERIC(8,2) CHECK > 0`, `price_elasticity NUMERIC(5,3) CHECK > 0`, `spoilage_rate_daily NUMERIC(5,4) CHECK (0 <= x <= 0.5) DEFAULT 0`, `is_perishable BOOL NOT NULL DEFAULT false`, `weekend_demand_mult NUMERIC(5,3) CHECK > 0 DEFAULT 1.000`, `icon_key VARCHAR(32) NOT NULL`.  
  **Индексы:** `idx_products_category (category)`, `idx_products_name_lower (lower(name))`.

### 3.3 Магазины и остатки (Таблицы 5–6)
- **5. `stores`:** `id UUID PK`, `game_session_id UUID NOT NULL REFERENCES game_sessions(id) ON DELETE RESTRICT`, `name VARCHAR(100) NOT NULL`, `tier SMALLINT NOT NULL REFERENCES store_tiers(tier) ON DELETE RESTRICT`, `location_id INT NOT NULL REFERENCES location_templates(id) ON DELETE RESTRICT`, `reputation NUMERIC(5,2) NOT NULL DEFAULT 50.00 CHECK (reputation BETWEEN 0 AND 100)`, `is_active BOOL NOT NULL DEFAULT true`, `opened_on_day INT NOT NULL CHECK >= 1`, `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`.  
  **Индекс:** `idx_stores_game (game_session_id)`.
- **6. `store_inventory`:** `id UUID PK`, `store_id UUID NOT NULL REFERENCES stores(id) ON DELETE RESTRICT`, `product_id INT NOT NULL REFERENCES products(id) ON DELETE RESTRICT`, `is_listed BOOL NOT NULL DEFAULT true`, `quantity INT NOT NULL DEFAULT 0 CHECK >= 0`, `carrying_value NUMERIC(14,2) NOT NULL DEFAULT 0.00 CHECK >= 0`, `cost_pool_qty INT NOT NULL DEFAULT 0 CHECK >= 0`, `cost_pool_value NUMERIC(14,2) NOT NULL DEFAULT 0.00 CHECK >= 0`, `avg_unit_cost NUMERIC(14,4) NOT NULL DEFAULT 0.0000 CHECK >= 0`, `retail_price NUMERIC(14,2) NOT NULL CHECK > 0`, `demand_index NUMERIC(6,4) NOT NULL DEFAULT 1.0000 CHECK (demand_index BETWEEN 0.4000 AND 1.8000)`, `perceived_ref_price NUMERIC(14,2) NOT NULL CHECK > 0`, `auto_restock_enabled BOOL NOT NULL DEFAULT false`, `reorder_point INT NOT NULL DEFAULT 10 CHECK >= 0`, `reorder_quantity INT NOT NULL DEFAULT 25 CHECK >= 0`, `consecutive_stockout_days INT NOT NULL DEFAULT 0 CHECK >= 0`.  
  **Ограничения/Индексы:** `UNIQUE (store_id, product_id)`, `CHECK ((quantity = 0 AND carrying_value = 0.00 AND avg_unit_cost = 0.0000 AND cost_pool_qty = 0 AND cost_pool_value = 0.00) OR (quantity > 0 AND cost_pool_qty >= quantity AND cost_pool_value >= carrying_value))`, `idx_store_inventory_auto (store_id) WHERE auto_restock_enabled = true`. *(Примечание: 3 столбца `carrying_value`, `cost_pool_qty`, `cost_pool_value` вводятся по `ADR-01`/`ADR-02` отдельной инкрементальной миграцией после принятия v1.2.2; ревизия `20261215_0001` не изменяется).*

### 3.4 Финансовые, складские и операционные журналы (Таблицы 7–12 — `ON DELETE RESTRICT`)
- **7. `business_operations` (Append-Only):** `id UUID PK`, `seq_no BIGSERIAL UNIQUE NOT NULL`, `game_session_id UUID NOT NULL REFERENCES game_sessions(id) ON DELETE RESTRICT`, `store_id UUID NULL REFERENCES stores(id) ON DELETE RESTRICT`, `game_day INT NOT NULL CHECK >= 1`, `operation_type VARCHAR(24) NOT NULL CHECK (operation_type IN ('INITIAL_CAPITAL','SALE','PURCHASE','AUTO_PURCHASE','SPOILAGE','OPEX','UPGRADE','STORE_OPENING','OWNER_WITHDRAWAL'))`, `actor_label VARCHAR(80) NULL`, `total_units_delta INT NOT NULL DEFAULT 0`, `business_cash_delta NUMERIC(14,2) NOT NULL DEFAULT 0.00`, `owner_wallet_delta NUMERIC(14,2) NOT NULL DEFAULT 0.00`, `inventory_cost_delta NUMERIC(14,2) NOT NULL DEFAULT 0.00`, `business_cash_after NUMERIC(14,2) NOT NULL`, `summary VARCHAR(255) NOT NULL`, `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`.  
  **Индексы:** `idx_ops_game_day_seq (game_session_id, game_day DESC, seq_no DESC)`, `idx_ops_game_type_day (game_session_id, operation_type, game_day DESC)`, `idx_ops_game_store_day (game_session_id, store_id, game_day DESC)`.
- **8. `ledger_entries` (Append-Only):** `id BIGSERIAL PK`, `operation_id UUID NOT NULL REFERENCES business_operations(id) ON DELETE RESTRICT`, `game_session_id UUID NOT NULL REFERENCES game_sessions(id) ON DELETE RESTRICT`, `store_id UUID NULL REFERENCES stores(id) ON DELETE RESTRICT`, `game_day INT NOT NULL CHECK >= 1`, `entry_type VARCHAR(32) NOT NULL CHECK (entry_type IN ('INITIAL_CAPITAL','SALE_REVENUE','PURCHASE_EXPENSE','AUTO_PURCHASE_EXPENSE','RENT_EXPENSE','SALARY_EXPENSE','UTILITY_EXPENSE','UPGRADE_COST','STORE_OPENING_COST','OWNER_WITHDRAWAL'))`, `amount NUMERIC(14,2) NOT NULL CHECK (amount <> 0)`, `balance_after NUMERIC(14,2) NOT NULL`, `description VARCHAR(255) NOT NULL`, `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`.  
  **Индексы:** `idx_ledger_op (operation_id)`, `idx_ledger_game_day (game_session_id, game_day DESC, id DESC)`, `idx_ledger_game_type_day (game_session_id, entry_type, game_day)`.
- **9. `owner_wallet_transactions` (Append-Only):** `id BIGSERIAL PK`, `operation_id UUID UNIQUE NOT NULL REFERENCES business_operations(id) ON DELETE RESTRICT`, `ledger_entry_id BIGINT UNIQUE NOT NULL REFERENCES ledger_entries(id) ON DELETE RESTRICT`, `game_session_id UUID NOT NULL REFERENCES game_sessions(id) ON DELETE RESTRICT`, `game_day INT NOT NULL CHECK >= 1`, `tx_type VARCHAR(32) NOT NULL CHECK (tx_type IN ('WITHDRAWAL_FROM_BUSINESS'))`, `amount NUMERIC(14,2) NOT NULL CHECK (amount > 0)`, `wallet_balance_after NUMERIC(14,2) NOT NULL CHECK >= 0`, `note VARCHAR(255) NULL`, `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`.  
  **Индекс:** `idx_owner_wallet_game_day (game_session_id, game_day DESC, id DESC)`.
- **10. `inventory_movements` (Append-Only):** `id BIGSERIAL PK`, `operation_id UUID NOT NULL REFERENCES business_operations(id) ON DELETE RESTRICT`, `game_session_id UUID NOT NULL REFERENCES game_sessions(id) ON DELETE RESTRICT`, `store_id UUID NOT NULL REFERENCES stores(id) ON DELETE RESTRICT`, `product_id INT NOT NULL REFERENCES products(id) ON DELETE RESTRICT`, `game_day INT NOT NULL CHECK >= 1`, `movement_type VARCHAR(24) NOT NULL CHECK (movement_type IN ('PURCHASE','AUTO_PURCHASE','SALE','SPOILAGE'))`, `quantity_delta INT NOT NULL CHECK (quantity_delta <> 0)`, `balance_after_qty INT NOT NULL CHECK >= 0`, `unit_cost NUMERIC(14,4) NOT NULL CHECK >= 0`, `total_cost NUMERIC(14,2) NOT NULL CHECK >= 0`, `unit_retail_price NUMERIC(14,2) NULL CHECK (unit_retail_price IS NULL OR unit_retail_price > 0)`, `line_revenue NUMERIC(14,2) NULL`, `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`.  
  **Индексы:** `idx_inv_mov_op (operation_id)`, `idx_inv_mov_store_prod (store_id, product_id, id DESC)`, `idx_inv_mov_game_day (game_session_id, game_day DESC)`.
- **11. `purchase_orders`:** `id UUID PK`, `operation_id UUID UNIQUE NULL REFERENCES business_operations(id) ON DELETE RESTRICT`, `game_session_id UUID NOT NULL REFERENCES game_sessions(id) ON DELETE RESTRICT`, `store_id UUID NOT NULL REFERENCES stores(id) ON DELETE RESTRICT`, `game_day INT NOT NULL CHECK >= 1`, `source VARCHAR(12) NOT NULL CHECK (source IN ('MANUAL','AUTO'))`, `status VARCHAR(16) NOT NULL CHECK (status IN ('COMPLETED','PARTIAL','SKIPPED'))`, `skip_reason VARCHAR(64) NULL`, `total_amount NUMERIC(14,2) NOT NULL CHECK >= 0`, `discount_rate NUMERIC(5,4) NOT NULL DEFAULT 0 CHECK (0 <= x < 0.5)`, `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`.  
  **CHECK:** `CHECK ((status = 'SKIPPED' AND operation_id IS NULL AND total_amount = 0) OR (status IN ('COMPLETED','PARTIAL') AND operation_id IS NOT NULL))`.  
  **Индекс:** `idx_po_game_day (game_session_id, game_day DESC, created_at DESC)`.
- **12. `purchase_order_items`:** `id UUID PK`, `purchase_order_id UUID NOT NULL REFERENCES purchase_orders(id) ON DELETE RESTRICT`, `product_id INT NOT NULL REFERENCES products(id) ON DELETE RESTRICT`, `requested_qty INT NOT NULL CHECK > 0`, `fulfilled_qty INT NOT NULL CHECK (fulfilled_qty >= 0 AND fulfilled_qty <= requested_qty)`, `unit_cost NUMERIC(14,2) NOT NULL CHECK > 0`, `line_total NUMERIC(14,2) NOT NULL CHECK >= 0`.  
  **Уникальность:** `UNIQUE (purchase_order_id, product_id)`.

### 3.5 Аудит адаптации, отчётность, события и идемпотентность (Таблицы 13–17 — `ON DELETE RESTRICT`)
- **13. `demand_reset_logs` (Append-Only):** `id UUID PK`, `game_session_id UUID NOT NULL REFERENCES game_sessions(id) ON DELETE RESTRICT`, `store_id UUID NOT NULL REFERENCES stores(id) ON DELETE RESTRICT`, `game_day INT NOT NULL CHECK >= 1`, `scope VARCHAR(16) NOT NULL CHECK (scope IN ('STORE','PRODUCTS'))`, `affected_product_ids JSONB NOT NULL`, `reputation_reset BOOL NOT NULL`, `reputation_before NUMERIC(5,2) NOT NULL`, `reputation_after NUMERIC(5,2) NOT NULL`, `snapshot_before_json JSONB NOT NULL`, `reason VARCHAR(255) NULL`, `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`.  
  **Индекс:** `idx_demand_reset_game_store (game_session_id, store_id, created_at DESC)`.
- **14. `daily_financial_reports` (Append-Only):** `id UUID PK`, `game_session_id UUID NOT NULL REFERENCES game_sessions(id) ON DELETE RESTRICT`, `store_id UUID NULL REFERENCES stores(id) ON DELETE RESTRICT`, `game_day INT NOT NULL CHECK >= 1`, `revenue`, `cogs`, `gross_profit`, `spoilage_loss`, `opex_total`, `net_profit`, `purchases_cash_out`, `capex_cash_out`, `owner_withdrawals_out NUMERIC(14,2) NOT NULL DEFAULT 0.00`, `net_cash_flow`, `business_cash_end NULL`, `owner_wallet_end NULL`, `inventory_value_end NOT NULL` (`== SUM(store_inventory.carrying_value)`), `business_equity_end NULL`, `total_owner_wealth_end NULL`, `units_sold INT NOT NULL`, `lost_demand_units INT NOT NULL` (`== SUM(final_lost_demand_qty)` по `ADR-05`), `reputation_end NUMERIC(5,2) NOT NULL`.  
  **Ограничения:**
  - `UNIQUE NULLS NOT DISTINCT (game_session_id, store_id, game_day)`
  - `CHECK ((store_id IS NULL AND business_cash_end IS NOT NULL AND owner_wallet_end IS NOT NULL AND business_equity_end IS NOT NULL AND total_owner_wealth_end IS NOT NULL) OR (store_id IS NOT NULL AND business_cash_end IS NULL AND owner_wallet_end IS NULL AND business_equity_end IS NULL AND total_owner_wealth_end IS NULL AND owner_withdrawals_out = 0.00))`
  **Индекс:** `idx_reports_game_day (game_session_id, game_day DESC)`.
- **15. `daily_product_metrics` (Append-Only):** `id UUID PK`, `game_session_id UUID NOT NULL REFERENCES game_sessions(id) ON DELETE RESTRICT`, `store_id UUID NOT NULL REFERENCES stores(id) ON DELETE RESTRICT`, `product_id INT NOT NULL REFERENCES products(id) ON DELETE RESTRICT`, `game_day INT NOT NULL CHECK >= 1`, `retail_price`, `ref_price`, `demanded_qty` (`primary_demand_qty`), `spillover_in_qty`, `sold_qty`, `lost_demand_qty` (`final_lost_demand_qty = primary_unmet_qty - spillover_out_qty` по `ADR-05`), `spoiled_qty`, `revenue`, `cogs`, `demand_factors_json JSONB NOT NULL` (включает `primary_unmet_qty`, `spillover_out_qty` и сигналы объяснения).  
  **Ограничения:** `UNIQUE (store_id, product_id, game_day)`.  
  **Индекс:** `idx_prod_metrics_game_day (game_session_id, game_day DESC)`.
- **16. `daily_events`:** `id UUID PK`, `game_session_id UUID NOT NULL REFERENCES game_sessions(id) ON DELETE RESTRICT`, `store_id UUID NULL REFERENCES stores(id) ON DELETE RESTRICT`, `game_day INT NOT NULL CHECK >= 1`, `severity VARCHAR(16) NOT NULL CHECK (severity IN ('INFO','WARNING','ALERT','MILESTONE'))`, `event_type VARCHAR(40) NOT NULL`, `message VARCHAR(255) NOT NULL`, `payload JSONB NOT NULL DEFAULT '{}'::jsonb`, `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`.  
  **Индекс:** `idx_events_game_day (game_session_id, game_day DESC, created_at DESC)`.
- **17. `idempotency_records`:** `id UUID PK`, `game_session_id UUID NOT NULL REFERENCES game_sessions(id) ON DELETE RESTRICT`, `idempotency_key VARCHAR(128) NOT NULL`, `endpoint VARCHAR(128) NOT NULL`, `request_hash CHAR(64) NOT NULL`, `response_status SMALLINT NOT NULL`, `response_body JSONB NOT NULL`, `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`.  
  **Ограничение:** `UNIQUE (game_session_id, idempotency_key, endpoint)`.

---

## 4. Защита Append-Only и правила архивирования

1. **DB-триггер неизменяемости (Alembic Migration):** на 7 append-only таблиц (`business_operations`, `ledger_entries`, `owner_wallet_transactions`, `inventory_movements`, `demand_reset_logs`, `daily_financial_reports`, `daily_product_metrics`) вешается триггер `BEFORE UPDATE OR DELETE FOR EACH ROW EXECUTE FUNCTION prevent_append_only_mutation()`, выбрасывающий исключение при любой попытке изменить или удалить историческую запись.
2. **Мягкое архивирование (Soft-Archive):** `DELETE /api/v1/games/{game_id}` не выполняет SQL `DELETE`; вместо этого проставляет `status = 'ARCHIVED'` и `archived_at = now()`. Архивная игра скрывается из списка активных (`?include_archived=false` по умолчанию), но остаётся доступной для аудита (`GET /operations`, `GET /audit/reconciliation`), а мутации в ней блокируются кодом `409 GAME_NOT_ACTIVE`.

---

## 5. Восемь инвариантов целостности данных

1. `game_sessions.business_cash_balance == SUM(ledger_entries.amount WHERE game_session_id = G)`.
2. `game_sessions.owner_wallet_balance == SUM(owner_wallet_transactions.amount WHERE game_session_id = G)` и `owner_wallet_balance >= 0`.
3. Каждая строка `owner_wallet_transactions` парно связана через `ledger_entry_id` и `operation_id` с `ledger_entries(OWNER_WITHDRAWAL)` при `ledger_entries.amount == -owner_wallet_transactions.amount`.
4. `store_inventory.quantity == SUM(inventory_movements.quantity_delta WHERE store_id = S AND product_id = P)`, `quantity >= 0`, `SUM(quantity) <= store_tier.storage_capacity`.
4b. **Точное сохранение стоимости запаса (`ADR-01`, `ADR-03`):** `store_inventory.carrying_value == SUM(CASE WHEN movement_type IN ('PURCHASE','AUTO_PURCHASE') THEN total_cost ELSE -total_cost END FROM inventory_movements WHERE store_id = S AND product_id = P)` и `cost_pool_value - carrying_value == F(cost_pool_qty - quantity)`.
5. Для каждой `business_operations`: `business_cash_delta == SUM(ledger_entries.amount)`, `owner_wallet_delta == SUM(owner_wallet_transactions.amount)`, `total_units_delta == SUM(inventory_movements.quantity_delta)`.
6. `business_equity_end(D) - business_equity_end(D-1) == net_profit(D) - capex_cash_out(D) - owner_withdrawals_out(D)`.
7. `total_owner_wealth_end(D) - total_owner_wealth_end(D-1) == net_profit(D) - capex_cash_out(D)`.
8. `daily_financial_reports(consolidated).revenue == SUM(ledger_entries.amount WHERE entry_type = 'SALE_REVENUE' AND game_day = D)`.
