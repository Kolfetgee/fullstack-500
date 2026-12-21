import { categories } from "./model";
import { lazy, Suspense, useState, type ReactNode } from "react";
import { ArrowRight, ArrowUpRight, Store, Wallet, Check } from "lucide-react";
import { storeURL, type Context } from "./Controls";
import {
  type Page,
  type Day,
  type Evaluation,
  decimal,
  cents,
  pct,
  rub,
  sum,
} from "./model";
import { gameURL, useRead } from "./api/game";
import { Journal } from "./Journal";
import { ProductArt, label } from "./Art";
import "./manage.css";
const Analytics = lazy(() => import("./Analytics"));
export const sections = [
  "Сводка",
  "Склад",
  "Операции",
  "Аналитика",
  "Развитие",
  "Кошелёк",
];
export function Office({
  c,
  page,
  open,
}: {
  c: Context;
  page: string;
  open: (name: string) => void;
}) {
  return (
    <>
      <div className="strip">
        {sections.map((i) => (
          <button key={i} aria-pressed={i === page} onClick={() => open(i)}>
            {i}
          </button>
        ))}
      </div>
      <div className="inner stack office" key={page}>
        {page === "Сводка" && <Dashboard c={c} />}
        {page === "Склад" && <Stock c={c} />}
        {page === "Операции" && <Journal c={c} />}
        {page === "Аналитика" && (
          <Suspense fallback="Читаем отчёты…">
            <Analytics c={c} />
          </Suspense>
        )}
        {page === "Развитие" && <Expansion c={c} />}
        {page === "Кошелёк" && <Purse c={c} />}
      </div>
    </>
  );
}
export const Field = ({
  name,
  children,
}: {
  name: string;
  children: ReactNode;
}) => (
  <div className="split fact">
    <span>{name}</span>
    <b>{children}</b>
  </div>
);
export const Pager = ({
  page,
  total,
  set,
  size = 20,
}: {
  page: number;
  total: number;
  set: (n: number) => void;
  size?: number;
}) =>
  total > size ? (
    <div className="split">
      <button className="link" disabled={!page} onClick={() => set(page - 1)}>
        Назад
      </button>
      {page + 1} / {Math.ceil(total / size)}
      <button
        className="link"
        disabled={(page + 1) * size >= total}
        onClick={() => set(page + 1)}
      >
        Дальше
      </button>
    </div>
  ) : null;
export const Empty = ({ error }: { error?: boolean }) => (
  <p className="hint">
    {error
      ? "Не удалось прочитать данные. Проверьте соединение и откройте раздел снова."
      : "Закройте первый день, чтобы увидеть отчёт."}
  </p>
);
function Dashboard({ c }: { c: Context }) {
  const { g, s } = c;
  const [day, set] = useState(Math.max(g.current_day - 1, 1));
  const q = useRead<Page<Day>>(
    gameURL(g.id) + "/reports/daily?day_from=" + day + "&day_to=" + day,
    g.version,
  );
  const d = q.data?.items[0];
  return (
    <>
      <div className="split">
        <h2>Сеть · День {g.current_day}</h2>
        <p>
          {s.name} · {s.tier_spec.name} · Репутация {decimal(s.reputation)}
        </p>
      </div>
      <div className="pair">
        <div className="hint info">
          <Field name="Касса">{rub(g.business_cash_balance)}</Field>
          <Field name="Стоимость запасов">{rub(g.inventory_value)}</Field>
          <Field name="Капитал бизнеса">{rub(g.business_equity)}</Field>
        </div>
        <div className="hint">
          <Field name="Кошелёк">{rub(g.owner_wallet_balance)}</Field>
          <Field name="Всего выведено">{rub(g.total_withdrawn)}</Field>
          <Field name="Состояние владельца">{rub(g.total_owner_wealth)}</Field>
        </div>
      </div>
      <div className="split">
        <h3>Отчёт по всей сети</h3>
        {g.current_day > 1 && (
          <label>
            День{" "}
            <input
              aria-label="Отчёт за день"
              type="number"
              value={day}
              min={1}
              max={g.current_day - 1}
              onChange={(e) =>
                set(
                  Math.min(
                    g.current_day - 1,
                    Math.max(1, Math.floor(+e.target.value)),
                  ),
                )
              }
            />
          </label>
        )}
      </div>
      {d ? (
        <div className="pair">
          <div>
            <h3>Прибыли и убытки</h3>
            <Field name="Выручка">{rub(d.revenue)}</Field>
            <Field name="Себестоимость продаж">{rub(d.cogs)}</Field>
            <Field name="Валовая прибыль">{rub(d.gross_profit)}</Field>
            <Field name="Порча">{rub(d.spoilage_loss)}</Field>
            <Field name="Операционные расходы">{rub(d.opex_total)}</Field>
            <Field name="Всего расходов">
              {rub(sum(d.cogs, d.spoilage_loss, d.opex_total))}
            </Field>
            <Field name="Чистая прибыль">
              <span
                className={cents(d.net_profit) < 0n ? "negative" : "positive"}
              >
                {rub(d.net_profit)}
              </span>
            </Field>
          </div>
          <div>
            <h3>Движение денег</h3>
            <Field name="Закупки">{rub(d.purchases_cash_out)}</Field>
            <Field name="Развитие сети">{rub(d.capex_cash_out)}</Field>
            <Field name="Вывод владельцу">{rub(d.owner_withdrawals_out)}</Field>
            <Field name="Денежный поток">{rub(d.net_cash_flow)}</Field>
            <Field name="Касса на конец дня">{rub(d.business_cash_end)}</Field>
            <Field name="Продано, шт.">{d.units_sold}</Field>
            <Field name="Упущено, шт.">{d.lost_demand_units}</Field>
          </div>
        </div>
      ) : q.isLoading ? (
        "Загрузка…"
      ) : (
        <Empty error={q.isError} />
      )}
      <p>
        Капитал равен сумме денег и запасов по учётной стоимости. Вывод
        переводит деньги между бизнесом и владельцем. Закупки и развитие меняют
        кассу, но не вычитаются напрямую из прибыли.
      </p>
    </>
  );
}
function Stock({ c }: { c: Context }) {
  const { s, catalog, inspect } = c;
  const [query, search] = useState(""),
    [stock, filter] = useState(""),
    [category, choose] = useState(""),
    [auto, mode] = useState("");
  const items = s.inventory.filter(
    (p) =>
      (p.name + p.sku_code).toLowerCase().includes(query.toLowerCase()) &&
      (!stock || p.stock_status === stock) &&
      (!category || p.category === category) &&
      (!auto || p.auto_restock_enabled === (auto === "yes")),
  );
  return (
    <>
      <div className="split">
        <h3>
          {s.name} · {s.storage_used} / {s.storage_capacity} шт.
        </h3>
        <b>{rub(s.inventory_value)}</b>
      </div>
      <div className="pair">
        <input
          aria-label="Товар или артикул"
          placeholder="Товар или артикул"
          value={query}
          onChange={(e) => search(e.target.value)}
        />
        <select
          aria-label="Запас"
          value={stock}
          onChange={(e) => filter(e.target.value)}
        >
          <option value="">Любой запас</option>
          <option value="out">Закончился</option>
          <option value="low">Мало</option>
          <option value="normal">Выше порога</option>
        </select>
        <select
          aria-label="Вид товара"
          value={category}
          onChange={(e) => choose(e.target.value)}
        >
          <option value="">Все категории</option>
          {catalog.categories.map((v) => (
            <option key={v} value={v}>
              {categories[v] || v}
            </option>
          ))}
        </select>
        <select
          aria-label="Способ пополнения"
          value={auto}
          onChange={(e) => mode(e.target.value)}
        >
          <option value="">Любое пополнение</option>
          <option value="yes">Автозакупка</option>
          <option value="no">Вручную</option>
        </select>
      </div>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              {[
                "Товар",
                "Запас",
                "Стоимость",
                "Ср. цена ед.",
                "В розницу",
                "Порча в день",
                "На полке",
              ].map((t) => (
                <th key={t}>{t}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {items.map((i) => (
              <tr key={i.product_id}>
                <td>
                  <button
                    className="line product"
                    title={i.name}
                    onClick={() => inspect(i.product_id)}
                  >
                    <ProductArt kind={i.icon_key} />
                    {label(i.icon_key)}
                    <ArrowUpRight />
                  </button>
                </td>
                <td
                  data-title="Остаток"
                  className={i.stock_status === "normal" ? "" : "negative"}
                >
                  {i.quantity} шт.{" "}
                  {i.stock_status === "out"
                    ? "· нет"
                    : i.stock_status === "low"
                      ? "· мало"
                      : ""}
                </td>
                <td data-title="Стоимость">{rub(i.carrying_value)}</td>
                <td data-title="Себестоимость ед.">
                  {i.avg_unit_cost.replace(".", ",")} ₽
                </td>
                <td data-title="В розницу">{rub(i.retail_price)}</td>
                <td data-title="Порча в день">{pct(i.spoilage_rate_daily)}</td>
                <td data-title="В продаже">
                  {i.is_listed ? "Да" : "Нет"}{" "}
                  {i.auto_restock_enabled ? "· авто" : ""}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!items.length && <p>Товары не найдены.</p>}
      {s.tier === 1 && (
        <p>
          После расширения откроются ещё шесть товаров.{" "}
          {catalog.products
            .filter((p) => p.min_store_tier > 1)
            .map((p) => p.name)
            .join(" · ")}
        </p>
      )}
      <p>
        Нажмите на товар для изменения цены, доступности и автозаказа. «Мало»
        означает остаток на уровне порога автозаказа или ниже.
      </p>
    </>
  );
}
const valid = (s: string) => /^\d{1,12}([,.]\d{1,2})?$/.test(s);
function Purse({ c }: { c: Context }) {
  const { g, run, busy } = c;
  const [v, set] = useState(""),
    [reserve, change] = useState(g.min_cash_reserve),
    [note, write] = useState(""),
    [page, move] = useState(0);
  const history = useRead<
    Page<{
      game_day: number;
      amount: string;
      wallet_balance_after: string;
      note?: string;
    }>
  >(
    gameURL(g.id) + "/owner-wallet/transactions?limit=20&offset=" + page * 20,
    g.version,
  );
  const over = valid(v) && cents(v) > cents(g.safe_withdrawable_amount);
  return (
    <>
      <div className="pair">
        <div className="stack">
          <div className="hint info">
            <Field name="В кошельке">{rub(g.owner_wallet_balance)}</Field>
            <Field name="В кассе">{rub(g.business_cash_balance)}</Field>
            <Field name="Можно вывести">
              {rub(g.safe_withdrawable_amount)}
            </Field>
          </div>
          <label>
            Сумма перевода, ₽
            <input
              aria-label="Сумма перевода"
              inputMode="decimal"
              placeholder="0,00"
              value={v}
              onChange={(e) => set(e.target.value)}
            />
          </label>
          <input
            aria-label="Заметка о переводе"
            placeholder="Заметка о переводе"
            value={note}
            maxLength={255}
            onChange={(e) => write(e.target.value)}
          />
          {over && (
            <p className="negative">Эта сумма превышает доступный остаток.</p>
          )}
          <button
            className="primary btn"
            disabled={busy || over || !valid(v) || cents(v) <= 0n}
            onClick={() =>
              run(
                "/owner-wallet/withdraw",
                { amount: v.replace(",", "."), note },
                "withdraw",
              )
            }
          >
            <Wallet />
            Перевести в кошелёк
          </button>
        </div>
        <div className="stack">
          <h3>Резерв бизнеса</h3>
          <p>
            Автозакупки и переводы оставляют эту сумму в кассе. Ручная закупка и
            ежедневные расходы могут уменьшить резерв.
          </p>
          <label>
            Резерв, ₽
            <input
              inputMode="decimal"
              value={reserve}
              onChange={(e) => change(e.target.value)}
            />
          </label>
          <button
            className="btn soft"
            disabled={
              busy ||
              !valid(reserve) ||
              cents(reserve) === cents(g.min_cash_reserve)
            }
            onClick={() =>
              run(
                "",
                { min_cash_reserve: reserve.replace(",", ".") },
                "reserve",
                "PATCH",
              )
            }
          >
            Сохранить резерв
          </button>
          <p>
            Обратных переводов нет. Изъятия не влияют на операционную прибыль и
            общую сумму состояния.
          </p>
        </div>
      </div>
      <h3>История переводов</h3>
      {history.isError ? (
        <Empty error />
      ) : history.data?.items.length ? (
        history.data.items.map((t, i) => (
          <Field
            key={i}
            name={"День " + t.game_day + " · " + (t.note || "Перевод")}
          >
            {rub(t.amount)} → {rub(t.wallet_balance_after)}
          </Field>
        ))
      ) : (
        <p>Переводов пока нет.</p>
      )}
      <Pager page={page} total={history.data?.total || 0} set={move} />
    </>
  );
}
function Conditions({ value: e }: { value: Evaluation }) {
  const msg: Record<string, string> = {
    MIN_DAY_NOT_MET: "Рано для расширения",
    MIN_REPUTATION_NOT_MET: "Нужна репутация от ",
    INSUFFICIENT_FUNDS: "Не хватает " + rub(e.cash_shortfall),
    TIER2_STORE_REQUIRED: "Сначала расширьте ларёк",
    MAX_STORES_REACHED: "Все точки уже открыты",
    GAME_NOT_ACTIVE: "Игра завершена",
  };
  return (
    <>
      {e.allowed ? (
        <p className="positive">Все условия выполнены</p>
      ) : (
        e.refusals.map((r) => (
          <p key={r.code} className="negative">
            {(msg[r.code] || r.message) +
              (r.code === "MIN_REPUTATION_NOT_MET"
                ? r.message.match(/>= ([\d.]+)/)?.[1] || "порога"
                : "")}
          </p>
        ))
      )}
    </>
  );
}
function Expansion({ c }: { c: Context }) {
  const { g, s, catalog, run, busy, select } = c;
  const [tier, setTier] = useState(1),
    [loc, choose] = useState(catalog.location_templates[0].id),
    [name, write] = useState("");
  const target = catalog.store_tiers.find((t) => t.tier === 2)!,
    area = catalog.location_templates.find((l) => l.id === loc)!;
  const offer = g.open_evaluations.find((e) => e.target_tier === tier)!,
    u = s.upgrade_evaluation,
    v = g.victory;
  const goals: [string, string, string, boolean][] = [
    [
      "Точки",
      String(g.stores.length),
      String(v.stores),
      g.stores.length >= v.stores,
    ],
    [
      "Состояние",
      rub(g.total_owner_wealth),
      rub(v.wealth),
      cents(g.total_owner_wealth) >= cents(v.wealth),
    ],
    [
      "Репутация",
      decimal(g.avg_reputation),
      decimal(v.reputation),
      +g.avg_reputation >= +v.reputation,
    ],
    [
      "Дней с прибылью подряд",
      String(g.consecutive_profitable_days),
      String(v.profitable_days),
      g.consecutive_profitable_days >= v.profitable_days,
    ],
  ];
  return (
    <>
      <h3>Цели для победы</h3>
      <div className="pair goals">
        {goals.map(([title, a, b, done]) => (
          <Field key={title} name={title}>
            <span className={"line " + (done ? "positive" : "")}>
              {done && <Check />}
              {a} / {b}
            </span>
          </Field>
        ))}
      </div>
      <p>
        Сетевая скидка {pct(g.network_discount_bonus)} · Дней с отрицательной
        кассой {g.consecutive_negative_cash_days} из {v.negative_days}.
        Банкротство наступает также при отрицательном капитале.
      </p>
      <div className="pair">
        <div className="hint info stack">
          <h3>
            {s.name} · {s.tier_spec.name}
          </h3>
          {u ? (
            <>
              <p>
                С дня {target.min_day_required}, репутация точки от{" "}
                {decimal(target.min_reputation_required)}. Сейчас{" "}
                {decimal(s.reputation)}.
              </p>
              <Field name="Вместимость">
                {s.storage_capacity} → {target.storage_capacity}
              </Field>
              <Field name="Полки">
                {s.tier_spec.max_sku_slots} → {target.max_sku_slots}
              </Field>
              <Field name="Трафик">×{decimal(target.foot_traffic_mult)}</Field>
              <Field name="Скидка точки">
                {pct(target.wholesale_discount_rate)}
              </Field>
              <Conditions value={u} />
              <button
                className="btn primary"
                disabled={busy || !u.allowed}
                onClick={() => run(storeURL(s) + "/upgrade", {}, "upgrade")}
              >
                <Store />
                Расширить за {rub(u.required_cash)}
              </button>
            </>
          ) : (
            <p>Достигнут максимальный уровень магазина.</p>
          )}
          {g.stores
            .filter((x) => x.id !== s.id)
            .map((x) => (
              <button className="link" key={x.id} onClick={() => select(x.id)}>
                {x.name}
                <ArrowRight />
              </button>
            ))}
        </div>
        <div className="hint stack">
          <h3>Новая точка</h3>
          <input
            aria-label="Название точки"
            placeholder="Название точки"
            maxLength={100}
            value={name}
            onChange={(e) => write(e.target.value)}
          />
          <select
            aria-label="Формат"
            value={tier}
            onChange={(e) => setTier(+e.target.value)}
          >
            {catalog.store_tiers.map((t) => (
              <option key={t.tier} value={t.tier}>
                {t.name}
              </option>
            ))}
          </select>
          <select
            aria-label="Район"
            value={loc}
            onChange={(e) => choose(+e.target.value)}
          >
            {catalog.location_templates.map((l) => (
              <option key={l.id} value={l.id}>
                {l.name}
              </option>
            ))}
          </select>
          <p>
            Трафик ×{decimal(area.traffic_mult)} · Аренда ×
            {decimal(area.rent_mult)} · Чувствительность к цене ×
            {decimal(area.price_sensitivity_mult)} · Сетевая скидка после
            открытия {pct(offer.projected_network_discount_bonus!)}
          </p>
          <Conditions value={offer} />
          <button
            className="btn primary"
            disabled={busy || !offer.allowed || !name.trim()}
            onClick={() =>
              run(
                "/stores",
                { name, location_id: loc, initial_tier: tier },
                "expand",
              )
            }
          >
            Открыть за {rub(offer.required_cash)}
          </button>
        </div>
      </div>
    </>
  );
}
