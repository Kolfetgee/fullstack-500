# FULLSTACK-500 — REST API Specification (v1.2.2 — FROZEN)

**Base URL:** `/api/v1`  
**Успешные ответы:** `Content-Type: application/json; charset=utf-8`  
**Ошибки:** строгий **RFC 7807** (`Content-Type: application/problem+json; charset=utf-8`) с 5 стандартными полями (`type`, `title`, `status`, `detail`, `instance`) + extension-полями (`error_code`, `request_id`, `details`).  
**Денежные значения:** строки `NUMERIC(14,2)` (`"150000.00"`, включая `carrying_value` по `ADR-01`), кэшированный MWAC `avg_unit_cost` — строки `NUMERIC(14,4)` (`"87.5000"`).  
**Профиль игрока:** заголовок `X-Player-Token: <uuid>` (получается через `POST /api/v1/session/init`).  
**Идемпотентность и конкурентность:**
- Все денежные, складские, симуляционные, изъятные, прогрессионные и сбросные `POST`-мутации требуют обязательный заголовок `Idempotency-Key: <uuid-v4>` (хранится в `idempotency_records`, `UNIQUE(game_session_id, idempotency_key, endpoint)`, проверка `request_hash` SHA-256 → `409 IDEMPOTENCY_CONFLICT`).
- Все мутации состояния игры поддерживают `expected_version` (для `advance-day` и `simulate` — обязательное поле; при несовпадении → `409 VERSION_CONFLICT`) и сериализуются на сервере через `SELECT ... FOR UPDATE` на `game_sessions`.
- **Пагинация (`GET` коллекций):** `{ "items": [...], "total": <int>, "limit": 50, "offset": 0 }` (`limit`: `1..200`, default `50`).

---

## 1. Формат ошибок RFC 7807 (`application/problem+json`)

```json
{
  "type": "https://fullstack-500.local/problems/reserve-violation",
  "title": "Business Cash Reserve Violation",
  "status": 422,
  "detail": "Изъятие 140000.00 RUB нарушает неснижаемый резерв бизнеса (10000.00 RUB). Доступно к выводу: 137200.00 RUB.",
  "instance": "/api/v1/games/8a4f2c10-5b9a-4e82-9d71-33a1b84e9012/owner-wallet/withdraw",
  "error_code": "RESERVE_VIOLATION",
  "request_id": "req_01JFX9K2M4",
  "details": {
    "requested": "140000.00",
    "business_cash_balance": "147200.00",
    "min_cash_reserve": "10000.00",
    "safe_withdrawable_amount": "137200.00"
  }
}
```

### Полный реестр кодов ошибок

| HTTP `status` | `error_code` | `type` URI suffix | Когда возвращается |
|---:|---|---|---|
| `400` | `VALIDATION_ERROR` | `/problems/validation-error` | Ошибка схемы, `amount <= 0`, `retail_price <= 0`, `days` вне `1..30`, отсутствует `Idempotency-Key` |
| `401` | `UNAUTHORIZED` | `/problems/unauthorized` | Отсутствует или невалиден `X-Player-Token` |
| `403` | `FORBIDDEN` | `/problems/forbidden` | Доступ к чужой `game_session` |
| `404` | `NOT_FOUND` | `/problems/not-found` | Не найдена игра, магазин, SKU или операция |
| `409` | `IDEMPOTENCY_CONFLICT` | `/problems/idempotency-conflict` | Тот же `Idempotency-Key` отправлен с другим телом запроса |
| `409` | `VERSION_CONFLICT` | `/problems/version-conflict` | `expected_version != game_sessions.version` |
| `409` | `GAME_NOT_ACTIVE` | `/problems/game-not-active` | Попытка мутации игры со статусом `BANKRUPT` или `ARCHIVED` |
| `422` | `INSUFFICIENT_FUNDS` | `/problems/insufficient-funds` | Недостаточно `business_cash_balance` для закупки, апгрейда, открытия точки или изъятия |
| `422` | `RESERVE_VIOLATION` | `/problems/reserve-violation` | Сумма изъятия `<= business_cash_balance`, но превышает `safe_withdrawable_amount = max(0, business_cash_balance - min_cash_reserve)` |
| `422` | `STORAGE_CAPACITY_EXCEEDED` | `/problems/storage-capacity-exceeded` | Закупка превышает `store_tiers.storage_capacity` |
| `422` | `SKU_SLOTS_EXCEEDED` | `/problems/sku-slots-exceeded` | Превышен лимит активных полок `store_tiers.max_sku_slots` |
| `422` | `TIER_REQUIREMENT_NOT_MET` | `/problems/tier-requirement-not-met` | Не выполнены требования дня / репутации / уровня для апгрейда или новой точки |
| `422` | `PRODUCT_TIER_LOCKED` | `/problems/product-tier-locked` | Товар недоступен на текущем `tier` магазина |

---

## 2. Полный реестр REST-эндпоинтов (ровно 29 эндпоинтов MVP)

### 2.1 Session, Catalog & Health (3)
| Метод | Путь | Idempotency | Описание |
|---|---|---|---|
| `POST` | `/session/init` | — | Инициализировать локальный профиль (`{}` или `{"player_token": "..."}`) → `200` `{"player_token": "<uuid>"}` |
| `GET` | `/catalog/reference` | — | Справочники: `products`, `store_tiers`, `location_templates`, `categories` |
| `GET` | `/health` | — | Состояние API и PostgreSQL (`200 OK` / `503 Service Unavailable`) |

### 2.2 Games & Archiving (5)
| Метод | Путь | Idempotency | Описание |
|---|---|---|---|
| `GET` | `/games` | — | Список игр игрока (`include_archived=false` по умолчанию, `limit`, `offset`) |
| `POST` | `/games` | Опционально | Создать игру (`name`, опциональный `rng_seed`) → `201 Created` (`150000.00` бизнес, `0.00` кошелёк, `10000.00` резерв, Ларёк #1) |
| `GET` | `/games/{game_id}` | — | Полное состояние игры (оба баланса, `min_cash_reserve`, `safe_withdrawable_amount`, магазины, прогресс, последние события) |
| `PATCH` | `/games/{game_id}` | — | Обновить `name` и/или `min_cash_reserve` (проверяет `expected_version` при передаче) |
| `DELETE` | `/games/{game_id}` | — | **Soft-Archive:** переводит игру в `status='ARCHIVED'`, `archived_at=now()`, возвращает `200 OK`; история в БД не удаляется |

### 2.3 Store Inventory, Search & Pricing (3)
| Метод | Путь | Idempotency | Описание |
|---|---|---|---|
| `GET` | `/games/{game_id}/stores/{store_id}` | — | Состояние точки для визуальной сцены (полки, остатки, `carrying_value`, `avg_unit_cost`, цены, репутация, условия апгрейда) |
| `GET` | `/games/{game_id}/stores/{store_id}/inventory` | — | **Поиск и фильтрация товаров:** `q`, `category`, `stock_status` (`all\|low\|out`), `auto_restock` (`true\|false`), `sort` (включает `carrying_value` и `avg_unit_cost`) |
| `PATCH` | `/games/{game_id}/stores/{store_id}/inventory/{product_id}` | — | Обновить `retail_price`, `is_listed`, `auto_restock_enabled`, `reorder_point`, `reorder_quantity` |

### 2.4 Procurement & Business Expansion (3)
| Метод | Путь | Idempotency | Описание |
|---|---|---|---|
| `POST` | `/games/{game_id}/stores/{store_id}/purchases` | **Обязательно** | Ручная закупка `items: [{product_id, quantity}]` за счёт `business_cash_balance` → `201 Created` |
| `POST` | `/games/{game_id}/stores/{store_id}/upgrade` | **Обязательно** | Апгрейд `Tier 1 (Ларёк) -> Tier 2 (Магазин)` (`{expected_version?}`) → `200 OK` |
| `POST` | `/games/{game_id}/stores` | **Обязательно** | Открыть новую точку (`name`, `location_id`, `initial_tier`, `expected_version?`) → `201 Created` |

### 2.5 Owner Wallet (3)
| Метод | Путь | Idempotency | Описание |
|---|---|---|---|
| `GET` | `/games/{game_id}/owner-wallet` | — | `business_cash_balance`, `min_cash_reserve`, `safe_withdrawable_amount`, `owner_wallet_balance`, `total_withdrawn` |
| `POST` | `/games/{game_id}/owner-wallet/withdraw` | **Обязательно** | Атомарно изъять `amount` (`0 < amount <= safe_withdrawable_amount`) + `note?` → `201 Created` |
| `GET` | `/games/{game_id}/owner-wallet/transactions` | — | Пагинированная append-only история изъятий (`day_from`, `day_to`, `limit`, `offset`) |

### 2.6 Simulation & Adaptive Demand Reset (4)
| Метод | Путь | Idempotency | Описание |
|---|---|---|---|
| `POST` | `/games/{game_id}/advance-day` | **Обязательно** | Выполнить 1 день (`{expected_version}`), вернуть `scene_replay` и отчёты → `200 OK` |
| `POST` | `/games/{game_id}/simulate` | **Обязательно** | **Bulk Simulation** (`{days: 1..30, expected_version}`, пресет `7`) через реальный игровой движок → `200 OK` |
| `POST` | `/games/{game_id}/stores/{store_id}/demand-reset` | **Обязательно** | Сбросить параметры адаптации (`scope: "STORE"\|"PRODUCTS"`, `product_ids?`, `reset_reputation`, `reason?`, `expected_version?`) → `200 OK` |
| `GET` | `/games/{game_id}/demand-resets` | — | Пагинированная история сбросов (`store_id?`, `limit`, `offset`) |

### 2.7 Search, Audit, Reconciliation & Reports (8)
| Метод | Путь | Описание |
|---|---|---|
| `GET` | `/games/{game_id}/operations` | Пагинированный аудит `business_operations`: `type`, `store_id`, `day_from`, `day_to`, `product_id`, `category`, `q`, `limit`, `offset` |
| `GET` | `/games/{game_id}/operations/{operation_id}` | Полные связи операции: `ledger_entries[]`, `owner_wallet_transaction`, `inventory_movements[]`, `purchase_order` |
| `GET` | `/games/{game_id}/audit/reconciliation` | Сверка итогов с журналами (`day_from?`, `day_to?`, `store_id?`) → `status: "MATCH"\|"MISMATCH"` + 6 проверок (включая `inventory_carrying_value_vs_movements` с допуском `0.00` по `ADR-03`) |
| `GET` | `/games/{game_id}/reports/daily` | Дневные P&L и балансовые отчёты (`scope=consolidated` [default] или `store_id=<uuid>`, `day_from`, `day_to`; `lost_demand_units` = `SUM(final_lost_demand_qty)` по `ADR-05`) |
| `GET` | `/games/{game_id}/reports/daily/{day}/products` | Метрики и 8-факторный разбор спроса по SKU за день `day` (`store_id?`; `lost_demand_qty` = `final_lost_demand_qty`, `demand_factors_json` содержит `primary_unmet_qty`, `spillover_out_qty` и честные сигналы перетока по `ADR-05`/`ADR-06`) |
| `GET` | `/games/{game_id}/ledger` | Пагинированный денежный журнал бизнеса (`store_id`, `entry_type`, `day_from`, `day_to`, `limit`, `offset`) |
| `GET` | `/games/{game_id}/inventory-movements` | Пагинированный складской журнал (`store_id`, `product_id`, `movement_type`, `day_from`, `day_to`, `limit`, `offset`) |
| `GET` | `/games/{game_id}/events` | Пагинированная лента событий и уведомлений автоматизации (`store_id`, `severity`, `day_from`, `day_to`, `limit`, `offset`) |

---

## 3. Схемы ключевых запросов и ответов (Иллюстративные примеры контракта)

> *Примечание: числовые значения в JSON-примерах ниже являются иллюстративными примерами структуры контракта, а не результатом запуска программы.*

### 3.1 `POST /api/v1/games/{game_id}/owner-wallet/withdraw`
**Headers:** `X-Player-Token: <uuid>`, `Idempotency-Key: <uuid-v4>`  
**Request:**
```json
{
  "amount": "20000.00",
  "note": "Дивиденды владельца",
  "expected_version": 5
}
```
**Response (`201 Created`):**
```json
{
  "transaction_id": 1,
  "operation_id": "9a1c3f10-7711-44bb-8211-00aa9911bb01",
  "ledger_entry_id": 42,
  "game_day": 1,
  "amount": "20000.00",
  "business_cash_balance_after": "127200.00",
  "min_cash_reserve": "10000.00",
  "safe_withdrawable_amount_after": "117200.00",
  "owner_wallet_balance_after": "20000.00",
  "operating_net_profit_affected": false,
  "version": 6,
  "note": "Дивиденды владельца"
}
```

### 3.2 `POST /api/v1/games/{game_id}/simulate` (Bulk Simulation — «Симуляция 7 дней»)
**Headers:** `X-Player-Token: <uuid>`, `Idempotency-Key: <uuid-v4>`  
**Request:**
```json
{
  "days": 7,
  "expected_version": 6
}
```
**Response (`200 OK` — иллюстративная структура):**
```json
{
  "days_requested": 7,
  "days_simulated": 7,
  "start_day": 2,
  "end_day": 8,
  "next_day": 9,
  "stopped_early": false,
  "stop_reason": null,
  "game_status": "ACTIVE",
  "version": 13,
  "operations_created": {
    "total": 240,
    "sales": 205,
    "auto_purchases": 7,
    "opex": 21,
    "spoilage": 7
  },
  "period_totals": {
    "revenue": "98500.00",
    "cogs": "47200.00",
    "gross_profit": "51300.00",
    "spoilage_loss": "950.00",
    "opex_total": "26600.00",
    "net_profit": "23750.00",
    "auto_purchases_cash_out": "49100.00",
    "owner_withdrawals_out": "0.00",
    "units_sold": 1020,
    "lost_demand_units": 12
  },
  "balances_after": {
    "business_cash_balance": "149850.00",
    "min_cash_reserve": "10000.00",
    "safe_withdrawable_amount": "139850.00",
    "owner_wallet_balance": "20000.00",
    "inventory_value": "18200.00",
    "business_equity": "168050.00",
    "total_owner_wealth": "188050.00"
  },
  "scene_highlights": {
    "sampled_customer_visits": 20,
    "deliveries_count": 7,
    "stockout_alerts_count": 1
  },
  "audit_filter_hint": {
    "day_from": 2,
    "day_to": 8
  }
}
```

### 3.3 `DELETE /api/v1/games/{game_id}` (Soft-Archive)
**Response (`200 OK`):**
```json
{
  "id": "8a4f2c10-5b9a-4e82-9d71-33a1b84e9012",
  "status": "ARCHIVED",
  "archived_at": "2026-12-15T12:00:00Z",
  "version": 14,
  "history_preserved": true
}
```

### 3.4 `GET /api/v1/games/{game_id}/audit/reconciliation`
**Response (`200 OK` — иллюстративная структура):**
```json
{
  "status": "MATCH",
  "checked_scope": { "day_from": 1, "day_to": 8, "store_id": null },
  "checks": {
    "business_cash_vs_ledger": { "state_value": "149850.00", "ledger_sum": "149850.00", "delta": "0.00", "passed": true },
    "owner_wallet_vs_transactions": { "state_value": "20000.00", "ledger_sum": "20000.00", "delta": "0.00", "passed": true },
    "inventory_qty_vs_movements": { "mismatched_skus": 0, "passed": true },
    "inventory_carrying_value_vs_movements": { "mismatched_skus": 0, "delta": "0.00", "passed": true },
    "reports_revenue_vs_ledger_sales": { "reports_sum": "107500.00", "ledger_sum": "107500.00", "delta": "0.00", "passed": true },
    "equity_equation_check": { "expected_equity": "168050.00", "actual_equity": "168050.00", "delta": "0.00", "passed": true }
  }
}
```
