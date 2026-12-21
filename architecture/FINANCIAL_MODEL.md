# FULLSTACK-500 — Financial Model & Owner Wallet Specification (v1.2.2 — FROZEN)

Документ фиксирует единую финансовую модель прототипа (с учётом поправок `ADR-01`, `ADR-02`, `ADR-03`), гарантирующую строгое совпадение правил на Backend, в PostgreSQL и в UI с нулевым расхождением (`0.00`).

---

## 1. Восемь базовых финансовых величин и их точные определения

| Величина | Поле БД / API | Точная формула / Правило |
|---|---|---|
| **1. Business Cash** | `game_sessions.business_cash_balance` | Единый денежный баланс бизнеса (сети). Всегда равен `SUM(ledger_entries.amount)`. |
| **2. Min Cash Reserve** | `game_sessions.min_cash_reserve` | Единый защитный резерв бизнеса (`>= 0`, по умолчанию `10,000.00 ₽`, настраивается игроком через `PATCH /games/{id}`). Защищает кассу от обнуления как при автозакупках, так и при изъятиях владельца. |
| **3. Safe Withdrawable Amount** | `safe_withdrawable_amount` (вычисляемое) | `max(0.00, business_cash_balance - min_cash_reserve)`. **Единый лимит изъятия для Backend и UI.** |
| **4. Owner Wallet** | `game_sessions.owner_wallet_balance` | Отдельный личный баланс владельца (`>= 0`, старт `0.00 ₽`). Всегда равен `SUM(owner_wallet_transactions.amount)`. Никогда не смешивается с деньгами бизнеса и защищён при банкротстве бизнеса. |
| **5. Carrying Value, Cost Pool & MWAC COGS (`ADR-01`, `ADR-02`)** | `store_inventory.carrying_value` (`NUMERIC(14,2)`), `cost_pool_qty` (`INT`), `cost_pool_value` (`NUMERIC(14,2)`), `avg_unit_cost` (`NUMERIC(14,4)`) | `carrying_value` — **авторитетная** остаточная балансовая стоимость позиции (никогда не восстанавливается из `quantity * avg_unit_cost`). При закупке пул перебазируется: `Q_pool = new_qty`, `V_pool = carrying_value + purchase_cost`, `avg_unit_cost = q4(V_pool / Q_pool)`. При выбытии `k` ед. (продажа или порча) с `d_before = Q_pool - quantity` до `d_after = d_before + k`: `step_cost = F(d_after) - F(d_before)`, где `F(d) = floor((2 * C_pool * d + Q_pool) / (2 * Q_pool)) / 100` (`C_pool = int(V_pool * 100)`). При `new_qty == 0`: `carrying_value = 0.00`, `Q_pool = 0`, `V_pool = 0.00`, `avg_unit_cost = 0.0000`. |
| **6. Inventory Value (`ADR-01`, `ADR-03`)** | `inventory_value_end` | `SUM(store_inventory.carrying_value)` по всем позициям магазина или сети. Выполняется точный закон сохранения `Opening + Purchases = Closing + COGS + Spoilage` до `0.00`. |
| **7. Net Profit (Операционная прибыль)** | `daily_financial_reports.net_profit` | `Revenue - COGS - SpoilageLoss - OpExTotal`, где `OpExTotal = Rent + Salary + Utilities`. **Закупки (как обмен актива), CapEx и изъятия владельца (`owner_withdrawals_out`) НЕ уменьшают `Net Profit`!** |
| **8. Business Equity & Total Owner Wealth** | `business_equity_end`, `total_owner_wealth_end` | `BusinessEquity = BusinessCash + InventoryValue`; `TotalOwnerWealth = BusinessEquity + OwnerWallet`. |

---

## 2. Единое правило изъятия личных средств (Backend == UI)

Чтобы исключить расхождение между отображаемым лимитом в интерфейсе и серверной валидацией, действует одно строгое правило:

1. Вычисляется `safe_withdrawable_amount = max(0.00, business_cash_balance - min_cash_reserve)`.
2. **На сервере (`OwnerWalletService.withdraw`):**
   - если `amount <= 0` → `400 VALIDATION_ERROR`;
   - если `amount > business_cash_balance` → `422 INSUFFICIENT_FUNDS`;
   - если `business_cash_balance >= amount > safe_withdrawable_amount` → `422 RESERVE_VIOLATION` (с точным указанием `min_cash_reserve` и `safe_withdrawable_amount` в RFC 7807 `details`);
   - если `0 < amount <= safe_withdrawable_amount` → атомарная проводка: `business_cash_balance -= amount`, `owner_wallet_balance += amount`, запись `business_operations(OWNER_WITHDRAWAL)` + `ledger_entries(OWNER_WITHDRAWAL, -amount)` + `owner_wallet_transactions(WITHDRAWAL_FROM_BUSINESS, +amount, ledger_entry_id)`.
3. **В UI (`FinanceWalletPage` и модалка «Забрать в кошелёк»):**
   - поле ввода валидирует `0 < amount <= safe_withdrawable_amount`, кнопка «Макс.» подставляет `safe_withdrawable_amount`;
   - рядом выводится пояснение: «Учитывается резерв бизнеса (`min_cash_reserve`). Для вывода сверх лимита измените резерв в настройках бизнеса (вплоть до `0 ₽`).»

---

## 2.1 Точность расчётов, кумулятивное распределение и пределы PostgreSQL (`ADR-02`, `ADR-03`)

1. **Изолированный `Decimal` контекст:** все доменные расчёты выполняются внутри `decimal.localcontext()` с `prec = 28` и `rounding = ROUND_HALF_UP`, независимо от внешнего контекста процесса.
2. **Персистентные пределы PostgreSQL:**
   - `NUMERIC(14,2)`: `[-999999999999.99, 999999999999.99]` (`|x| < 10^12`).
   - `NUMERIC(14,4)`: `[-9999999999.9999, 9999999999.9999]` (`|x| < 10^10`).
   Значения вне этих пределов после квантования отклоняются контролируемой ошибкой домена до обращения к БД.
3. **Независимость от разбиения корзин (Partition Independence):** для любых эквивалентных последовательностей выбытия между закупками (как частичного, так и полного) с одинаковым порядком операций (в каноническом дне: сначала все продажи, затем вечерняя порча) телескопическая сумма $\sum (F(d_i) - F(d_{i-1})) = F(d_m) - F(d_0)$ гарантирует идентичный суммарный `COGS` и остаточную `carrying_value`. Экономически различные последовательности (например, продажа до закупки по иной цене vs после неё) не считаются эквивалентными.
4. **Нулевой допуск сверки:** искусственные допуски (`±0.01`) и скрытые корректировки прибыли запрещены.

### Контрольный пример смешанных закупок (`ADR-02`, `M1-F01`)
- Закупка `1 × 25.00` + закупка `1 × 23.75` → `quantity = 2`, `carrying_value = 48.75`, `Q_pool = 2`, `V_pool = 48.75`, `MWAC = 24.3750`.
- Продажа 2 ед. одним чеком: `COGS = F(2) - F(0) = 48.75`, остаток `0` / `0.00`.
- Продажа 2 ед. двумя чеками по 1 ед. (цена `55.00`, стартовая касса `100.00`):
  - Чек #1: `COGS_1 = F(1) - F(0) = 24.38`, `carrying_value = 24.37`, `Cash = 106.25`, `BusinessEquity = 130.62`, `ΔEquity = NetProfit = +30.62` (сходимость `0.00`).
  - Чек #2: `COGS_2 = F(2) - F(1) = 48.75 - 24.38 = 24.37`, суммарный `COGS = 48.75`, `carrying_value = 0.00`, `MWAC = 0.0000`.

---

## 3. Пояснение состава расходов и расчёта периода для игрока (Требование задания)

В разделе финансов UI и в `README.md` приводится явная расшифровка:
- **Выручка (`Revenue`):** сумма всех чеков покупателей за период.
- **Себестоимость проданного (`COGS`):** стоимость проданных единиц по средней закупочной цене (`MWAC`). *(Деньги за закупку уходят при поставке, а в прибыль себестоимость попадает в момент продажи — двойного списания нет).*
- **Убыток от порчи (`Spoilage`):** себестоимость испорченных на конец дня остатков (неденежное списание; деньги не списываются повторно).
- **Операционные расходы (`OpEx`):** ежедневная аренда + зарплаты персонала + коммунальные услуги.
- **Операционная прибыль (`Net Profit`):** `Выручка − COGS − Порча − OpEx`.
- **Отдельно от прибыли (Движение денег):** закупки пополняют склад (обмен денег на товар), апгрейды/открытие точек относятся к `CapEx`, а изъятия в личный кошелёк (`Owner Withdrawals`) отображаются отдельной строкой и не уменьшают прибыль бизнеса.

---

## 4. Контрольный числовой пример (Документальная проверка формул — Phase 01D)

> *Документальная арифметическая проверка формул; автотесты `T-OWN-01..03`, `T-COGS-01..03` имеют статус `PLANNED`.*

- **Старт:** `BusinessCash = 150,000.00 ₽`, `MinCashReserve = 10,000.00 ₽`, `OwnerWallet = 0.00 ₽`, `Inventory = 0.00 ₽`, `BusinessEquity = 150,000.00 ₽`, `TotalOwnerWealth = 150,000.00 ₽`.
- **День 1 (торговля):** закупка `100 × 80.00 = 8,000.00 ₽`; продажа `60 × 150.00 = 9,000.00 ₽` (`COGS = 4,800.00`, `GP = 4,200.00`); `OpEx = 3,800.00 ₽` → **`BusinessCash = 147,200.00 ₽`**, **`NetProfit = +400.00 ₽`**, **`safe_withdrawable_amount = 137,200.00 ₽`**.
- **Проверка блокировок:**
  - Запрос вывода `150,000.00 ₽` → `422 INSUFFICIENT_FUNDS`.
  - Запрос вывода `140,000.00 ₽` → `422 RESERVE_VIOLATION` (`140,000 > 137,200`).
- **Валидное изъятие `20,000.00 ₽` (`<= 137,200.00`):**
  - `BusinessCash = 127,200.00 ₽` (`>= 10,000.00`), `OwnerWallet = 20,000.00 ₽`, `Inventory = 40 × 80.00 = 3,200.00 ₽`.
  - `NetProfit` остался **`+400.00 ₽`**.
  - `BusinessEquity = 127,200.00 + 3,200.00 = 130,400.00 ₽ == 150,000.00 + 400.00 - 20,000.00`.
  - `TotalOwnerWealth = 130,400.00 + 20,000.00 = 150,400.00 ₽ == 150,000.00 + 400.00`.

---

## 5. Поведение при нехватке денег на заказ (Требование задания)
1. **Ручная закупка:** транзакция отклоняется целиком с `422 INSUFFICIENT_FUNDS` (RFC 7807), в UI показывается точная нехватка (`required` vs `available`), остатки и деньги не меняются.
2. **Автоматическая закупка (`Auto-Restock`):** использует `spendable = max(0, business_cash_balance - min_cash_reserve)`. При нехватке бюджета покупает максимально доступное целое число единиц (`status = 'PARTIAL'`) или пропускает позицию (`status = 'SKIPPED'`, `skip_reason = 'INSUFFICIENT_CASH'`) и записывает объяснение в `daily_events` для ленты событий игрока.

---

## 6. Экономика прогрессии MVP (`HYPOTHESIS`, калибруется на M2)
- **T1: Ларёк** — трафик `1.0x`, склад `200`, `6 SKU`, OpEx `3,800 ₽/день`, скидка `0%`, старт `150,000 ₽`.
- **T2: Магазин** — трафик `2.2x`, склад `600`, `12 SKU`, OpEx `9,500 ₽/день`, скидка `5%`, апгрейд `120,000 ₽` (`rep >= 55`, `day >= 5`).
- **Торговая сеть (2–3 точки):** открытие новой точки `100,000 ₽` (Ларёк) / `220,000 ₽` (Магазин) при >= 1 точке Tier 2 и `rep >= 60`; сетевая скидка `+3%` (2 точки) / `+5%` (3+ точек, суммарно до `15%`).
- **Победа (`WON`):** `>= 3` активных точек (мин. 1 Tier 2), `TotalOwnerWealth >= 1,000,000.00 ₽`, средняя репутация `>= 70.00`, `consecutive_profitable_days >= 5`.
- **Банкротство (`BANKRUPT`):** `business_cash_balance < 0` 3 дня подряд **ИЛИ** `BusinessEquity < 0` на конец дня (`owner_wallet_balance` не затрагивается).
