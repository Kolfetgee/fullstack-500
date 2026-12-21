# FULLSTACK-500 — Adaptive Demand, Bulk Simulation & Reset Specification (v1.2.2 — FROZEN)

---

## 1. Детерминированная формула адаптивного спроса

$$D_{raw}(s, p, d) = B_p \cdot M_{store}(s) \cdot M_{loc}(s) \cdot M_{cal}(p, d) \cdot M_{price}(s, p, d) \cdot M_{rep}(s, d) \cdot M_{hab}(s, p, d) \cdot \varepsilon(s, p, d)$$

| Фактор | Формула | Диапазон |
|---|---|---|
| $B_p$ | `products.base_daily_demand` | $> 0$ |
| $M_{store}(s)$ | `store_tiers.foot_traffic_mult` (`1.0` Ларёк / `2.2` Магазин) | `[1.0, 2.2]` |
| $M_{loc}(s)$ | `location_templates.traffic_mult` | `[0.85, 1.35]` |
| $M_{cal}(p, d)$ | `dow_mult(p, d % 7) * (1 + 0.08 * sin(2π * d / 28))` | `[0.82, 1.35]` |
| $M_{price}(s, p, d)$ | `0.00` при точном сравнении `retail_price > perceived_ref_price * 1.80`, иначе `clamp(r_exact^(-η_eff), 0.05, 2.50)` **до** финального округления `q4` (поддерживаются все цены `>= 0.01`, `ADR-04`) | `[0.00, 2.50]` |
| $M_{rep}(s, d)$ | `0.50 + (reputation / 100.0)` | `[0.50, 1.50]` |
| $M_{hab}(s, p, d)$ | `store_inventory.demand_index` | `[0.40, 1.80]` |
| $\varepsilon(s, p, d)$ | Детерминированный шум `SHA-256(seed, d, s, p)` → `clamp(Normal(1.0, 0.05), 0.85, 1.15)` | `[0.85, 1.15]` |

- **Нельзя продать товар, которого нет, и строгая консервация спроса (`ADR-05`):**
  - `primary_sold[p] = min(primary_demand[p], stock[p])`, `primary_unmet[p] = primary_demand[p] - primary_sold[p]`.
  - Внутрикатегорийный переток `<= floor(0.20 * SUM_cat(primary_unmet))` распределяется на выставленные (`is_listed = true`) SKU той же категории с `remaining_stock > 0` и точным ценовым условием `retail_price <= perceived_ref_price * 1.25` (`ADR-04`).
  - Фактически распределённый переток категории относится обратно к дефицитным SKU как `spillover_out_qty` (методом наибольших остатков пропорционально `primary_unmet`, tie-break по `product_id ASC`), так что `SUM_cat(spillover_out_qty) == SUM_cat(spillover_in_qty)`.
  - `sold_qty[p] = primary_sold[p] + spillover_in_qty[p]`; `final_lost_demand_qty[p] = primary_unmet[p] - spillover_out_qty[p]`.
  - **Инвариант сохранения спроса (категория и магазин):** `SUM(primary_demand_qty) == SUM(sold_qty) + SUM(final_lost_demand_qty)` (без двойного учёта).
  - **Запрет дубликатов SKU (`ADR-05`):** повторяющиеся `product_id` отклоняются с `ValueError` до начала расчётов спроса, корзин и сброса.
  - **Снятые с продажи товары (`is_listed = false`, `ADR-06`):** `primary_demand = 0`, `sold_qty = 0`, `price_cutoff_triggered = false`, нулевые клиентские реакции (`STOCKOUT`/`TOO_EXPENSIVE` не генерируются).
  - **Достоверность объяснения перетока (`ADR-06`):** сигнал получателя передаёт фактическое `added_units = spillover_in_qty` и реальный относительный прирост `(primary_demand + spillover_in) / primary_demand` (или `multiplier = None` при `primary_demand == 0`, без хардкода `1.2000`).

---

## 2. Архитектура Bulk Simulation («Симуляция 7 дней») — Чёткое разделение 4 уровней

Чтобы исключить подмену реальных данных расчётными оценками, модель массовой генерации операций разделена на 4 независимых уровня:

| Уровень | Сущность | Статус в Phase 01D | Назначение и гарантия |
|---|---|---|---|
| **Уровень 1: Математическая оценка (Design Estimate)** | Аналитическая прикидка порядка объёма данных для проектирования индексов и пагинации | `ESTIMATE` (**НЕ результат работы программы!**) | При 100% наличии 6 SKU в Ларьке ожидается порядок ~200–500 операций за 7 дней (зависит от цен, остатков и автозакупок игрока). Оценка никогда не используется вместо реального расчёта. |
| **Уровень 2: Генерация корзин (`domain/basket_generator.py`)** | Чистая детерминированная функция `generate_customer_baskets(seed, day, store_id, sold_by_sku)` | `DESIGNED / PLANNED (M1)` | Разбивает фактический проданный объём дня `sold_by_sku` на дискретные корзины покупателей (`1–2 SKU`, `1–2 ед./SKU`) со строгим инвариантом `SUM(basket_items.qty) == sold_qty[sku]`. |
| **Уровень 3: Реальное выполнение игрового движка (`DaySimulationService.simulate_days`)** | Цикл `for step in range(days): execute_single_day_in_tx()` | `DESIGNED / PLANNED (M2)` | Прогоняет реальную логику каждого дня: спрос, дефицит, чеки покупателей, списание порчи, OpEx, обновление адаптации, автозакупки, проверку `WON`/`BANKRUPT` с досрочной остановкой. |
| **Уровень 4: Фактическое сохранение в PostgreSQL** | Реальная вставка строк в БД внутри ACID-транзакции | `DESIGNED / PLANNED (M2)` | Каждая операция реально записывается в `business_operations`, `ledger_entries`, `inventory_movements`, `purchase_orders`, `daily_financial_reports`, `daily_product_metrics` и проверяется через `GET /operations` и `GET /audit/reconciliation`. |

### Единый критерий приёмки (`PASS`) для Bulk Simulation (`REQ-06`)
1. В базовом приёмочном сценарии (1 Ларёк, 6 закупленных SKU, активная автозакупка) один вызов `POST /api/v1/games/{game_id}/simulate {days: 7}` реально сохраняет в PostgreSQL **не менее 100 строк `business_operations`** (`>= 100`), включая `SALE`, `OPEX` и сработавшие `AUTO_PURCHASE` / `SPOILAGE`.
2. `COUNT(business_operations)` в PostgreSQL за `[start_day, end_day]` строго равен `response.operations_created.total`.
3. Эквивалентность: при одинаковом `rng_seed` результат `POST /simulate {days: 7}` полностью идентичен 7 последовательным вызовам `POST /advance-day` (балансы, остатки, репутация, число операций).
4. `GET /api/v1/games/{game_id}/audit/reconciliation` за период симуляции возвращает `status = "MATCH"` (`delta = "0.00"` по всем 5 проверкам).

---

## 3. Адаптация и Сброс параметров (`Adaptive Demand Reset`)

- **Ежедневное обновление (влияет только на будущие дни `D+1`, никогда не меняет прошлые операции, `ADR-04`/`ADR-06`):**
  - Все ценовые пороги (`1.05`, `1.20`) проверяются на точных `Decimal`-ценах до округления (`retail_price <= perceived_ref_price * 1.05`, `retail_price > perceived_ref_price * 1.20`).
  - `demand_index` ($\alpha_h = 0.15$, `[0.4000, 1.8000]`): растёт при высоком сервисе (`fill_rate >= 0.95`, `retail_price <= 1.05 * ref`), снижается при дефиците (`fill_rate < 0.85`) и завышении цен (`retail_price > 1.20 * ref`).
  - `stores.reputation` (`[0.00, 100.00]`): при `listed_sku_count == 0` не меняется; при наличии выставленных SKU ценовой штраф за позиции с `retail_price > 1.20 * ref` (включая позиции, обнулённые ценовой отсечкой `> 1.80`) применяется **всегда**, даже если `total_demanded == 0`; сервис-дельта (`fill_rate`) применяется при `total_demanded > 0`.
  - `perceived_ref_price` ($\alpha_p = 0.04$, `[0.85 * P_market, 1.15 * P_market]`): плавно якорится к цене игрока.
  - *Прозрачность параметров динамики (`ADR-06`):* конкретные шаги реализации M1.2 (целевой сдвиг `demand_index` `+0.12` / `-0.60 * deficit` / `-0.50 * over_excess` и шаги репутации `+1.00` / `-4.00 * deficit` / `-2.00 * overpriced_share`) являются параметрами реализации, подлежащими калибровке Balance Bot на M2, а не скрытой ребалансировкой.
- **Контракт SHA-256 PRNG (`ADR-06`):** сохраняется детерминированное кодирование `len(utf8(str(part))):utf8(str(part))|` с явной эквивалентностью `int` и его десятичной строки, фиксированными типами внутренних пространств имён (`demand_noise`, `baskets`) и обязательными Known-Answer Vectors (включая `2:42|3:day|1:1|` → `ddcbef406c213c735657484e5dc376e86b377db9b64233b42488dc4a642071f3`).
- **Сброс адаптации (`POST /api/v1/games/{game_id}/stores/{store_id}/demand-reset`):**
  - Сбрасывает `demand_index -> 1.0000`, `perceived_ref_price -> products.base_market_price`, `consecutive_stockout_days -> 0`, `stores.reputation -> 50.00` (при `reset_reputation = true`).
  - Фиксирует аудит «до/после» в append-only `demand_reset_logs` и событие в `daily_events`.
  - **Строго сохраняет неизменными** `business_operations`, `ledger_entries`, `inventory_movements`, `daily_financial_reports`, `daily_product_metrics`, `retail_price` и `quantity`.
