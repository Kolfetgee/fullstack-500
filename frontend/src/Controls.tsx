import { useState } from "react";
import {
  Boxes,
  Minus,
  Plus,
  RefreshCw,
  Truck,
  Check,
  ArrowRight,
} from "lucide-react";
import { label, ProductArt } from "./Art";
import {
  basket,
  decimal,
  pct,
  cents,
  rub,
  type Shop,
  type Game,
  type SKU,
  type Catalog,
  type Page,
  type Metric,
  type News,
  type Result,
} from "./model";
import { gameURL, useRead } from "./api/game";
export type Run = (
  path: string,
  data: object,
  kind: string,
  method?: string,
) => Promise<Result | undefined>;
export interface Context {
  g: Game;
  s: Shop;
  catalog: Catalog;
  run: Run;
  busy: boolean;
  inspect: (id: number) => void;
  select: (id: string) => void;
}
export const storeURL = (s: Shop) => "/stores/" + s.id;
export function Shelf({ c, p, buy }: { c: Context; p: SKU; buy: () => void }) {
  const { g, s, run, busy } = c;
  const [price, setPrice] = useState(p.retail_price),
    [listed, list] = useState(p.is_listed),
    [auto, toggle] = useState(p.auto_restock_enabled);
  const [point, setPoint] = useState(p.reorder_point),
    [qty, setQty] = useState(p.reorder_quantity);
  const url =
    gameURL(g.id) +
    "/reports/daily/" +
    (g.current_day - 1) +
    "/products?store_id=" +
    s.id;
  const metric = useRead<Page<Metric>>(
    g.current_day > 1 ? url : "",
    g.version,
  ).data?.items.find((i) => i.product_id === p.product_id);
  const changed =
    price !== p.retail_price ||
    auto !== p.auto_restock_enabled ||
    point !== p.reorder_point ||
    qty !== p.reorder_quantity ||
    listed !== p.is_listed;
  return (
    <form
      className="settings stack"
      onSubmit={async (e) => {
        e.preventDefault();
        await run(
          storeURL(s) + "/inventory/" + p.product_id,
          {
            retail_price: price.replace(",", "."),
            is_listed: listed,
            auto_restock_enabled: auto,
            reorder_point: point,
            reorder_quantity: qty,
          },
          "shelf",
          "PATCH",
        );
      }}
    >
      <div className="flex items-center gap-4">
        <span className="art">
          <ProductArt kind={p.icon_key} />
        </span>
        <div>
          <h2>{p.name}</h2>
          <p>
            {p.quantity} шт. на складе · Закупка {rub(p.purchase_price)}
          </p>
        </div>
      </div>
      {!s.storage_used && (
        <div className="hint">
          <b>Полки пока пусты</b>
          <p>
            Закажите первую партию, затем завершите день. Расходы начисляются и
            без продаж.
          </p>
        </div>
      )}
      <div className="split">
        <div>
          <b>Цена на полке</b>
          <p>На рынке {rub(p.base_market_price)}</p>
        </div>
        <label className="money">
          <input
            aria-label="Цена на полке"
            inputMode="decimal"
            value={price}
            required
            pattern="[0-9]{1,12}([.,][0-9]{1,2})?"
            onChange={(e) => setPrice(e.target.value)}
          />
          ₽
        </label>
      </div>
      <label className="split">
        <b>В продаже</b>
        <input
          type="checkbox"
          checked={listed}
          onChange={(e) => list(e.target.checked)}
        />
      </label>
      <div className="rule" />
      <label className="split">
        <b className="line">
          <RefreshCw />
          Автозакупка
        </b>
        <input
          type="checkbox"
          checked={auto}
          onChange={(e) => toggle(e.target.checked)}
        />
      </label>
      {auto ? (
        <div className="pair">
          <label>
            Остаток до, шт.
            <input
              value={point}
              type="number"
              min="0"
              max={s.storage_capacity}
              onChange={(e) => setPoint(+e.target.value)}
            />
          </label>
          <label>
            Заказать, шт.
            <input
              value={qty}
              type="number"
              min="1"
              max={s.storage_capacity}
              onChange={(e) => setQty(+e.target.value)}
            />
          </label>
        </div>
      ) : (
        <p>Пополнение после закрытия дня с учётом резерва и места на складе.</p>
      )}
      <div className="hint info">
        <b>
          Спрос ×{decimal(p.demand_index)} · Ориентир{" "}
          {rub(p.perceived_ref_price)}
        </b>
        <p>
          {metric
            ? "Вчера продано " +
              metric.sold_qty +
              " шт. · Потеряно " +
              metric.lost_demand_qty +
              " шт."
            : "После первого дня здесь появятся продажи и упущенный спрос."}
        </p>
      </div>
      {changed ? (
        <button
          className="btn primary"
          disabled={
            busy ||
            !/^\d{1,12}([,.]\d{1,2})?$/.test(price) ||
            cents(price) <= 0n
          }
        >
          <Check />
          Применить изменения
        </button>
      ) : (
        <button
          type="button"
          className="btn primary"
          disabled={busy}
          onClick={buy}
        >
          <Truck />
          {s.storage_used ? "Пополнить запасы" : "Первая закупка"}
          <ArrowRight />
        </button>
      )}
    </form>
  );
}
export function Supply({ c }: { c: Context }) {
  const { g, s, busy, run, catalog } = c;
  const [q, setQ] = useState<Record<number, number>>({});
  const { items, units, cost } = basket(s.inventory, q);
  const free = s.storage_capacity - s.storage_used;
  const warning =
    free < units
      ? "Не хватает места на складе"
      : cost > cents(g.business_cash_balance)
        ? "Не хватает денег в кассе"
        : cost > cents(g.safe_withdrawable_amount)
          ? "После закупки останется меньше резерва"
          : "";
  const fill = () =>
    setQ(
      Object.fromEntries(
        s.inventory.map((i) => [
          i.product_id,
          i.is_listed
            ? Math.max(
                0,
                Math.ceil(
                  Number(
                    catalog.products.find((x) => x.id === i.product_id)!
                      .base_daily_demand,
                  ) *
                    Number(s.tier_spec.foot_traffic_mult) *
                    1.3,
                ) - i.quantity,
              )
            : 0,
        ]),
      ),
    );
  return (
    <div className="stack supply">
      <div className="split">
        <div>
          <h2>Поставка</h2>
          <p>
            Свободно {free} шт. · Скидка {pct(s.inventory[0].discount_rate)}
          </p>
        </div>
        <button className="btn soft" disabled={busy} onClick={fill}>
          На день
        </button>
      </div>
      <div className="rows">
        {s.inventory.map((i) => {
          const pid = i.product_id;
          const update = (v: number) =>
            setQ({ ...q, [pid]: Math.max(0, Math.min(99999, Math.trunc(v))) });
          return (
            <div key={pid} className="order">
              <ProductArt kind={i.icon_key} />
              <div className="grow">
                <b>{label(i.icon_key)}</b>
                <p>
                  {rub(i.purchase_price)} · есть {i.quantity}
                </p>
              </div>
              <div className="step">
                <button
                  aria-label={"Уменьшить " + i.name}
                  onClick={() => update((q[pid] || 0) - 1)}
                  disabled={!q[pid]}
                >
                  <Minus />
                </button>
                <input
                  aria-label={"Заказать " + i.name}
                  inputMode="numeric"
                  value={q[pid] || ""}
                  placeholder="0"
                  onChange={(e) => {
                    if (/^\d*$/.test(e.target.value)) update(+e.target.value);
                  }}
                />
                <button
                  aria-label={"Добавить " + i.name}
                  onClick={() => update((q[pid] || 0) + 1)}
                >
                  <Plus />
                </button>
              </div>
            </div>
          );
        })}
      </div>
      <div className="split">
        <b>
          {units} шт. · {rub(cost)}
        </b>
        <button className="link" disabled={!units} onClick={() => setQ({})}>
          Очистить
        </button>
      </div>
      {warning && <p className="bad">{warning}</p>}
      <button
        className="btn primary"
        disabled={
          busy ||
          !items.length ||
          free < units ||
          cost > cents(g.business_cash_balance)
        }
        onClick={async () => {
          if (await run(storeURL(s) + "/purchases", { items }, "purchase"))
            setQ({});
        }}
      >
        <Boxes />
        Заказать за {rub(cost)}
      </button>
      <p>
        «На день» предлагает объём по базовому спросу с запасом 30%. Автозаказ
        настраивается на полке.
      </p>
    </div>
  );
}
export function Events({ c }: { c: Context }) {
  const [page, set] = useState(0);
  const r = useRead<Page<News>>(
    gameURL(c.g.id) + "/events?limit=20&offset=" + 20 * page,
    c.g.version,
  );
  return (
    <div className="stack">
      <h2>Дневник сети</h2>
      {r.isError
        ? "Не удалось загрузить события"
        : r.data?.items.map((e, i) => (
            <div key={i} className="note">
              <p>
                День {e.game_day} ·{" "}
                {c.g.stores.find((s) => s.id === e.store_id)?.name || c.g.name}
              </p>
              <b>
                {e.message}
                {e.payload?.unmet_units
                  ? " · " + e.payload.unmet_units + " шт."
                  : ""}
              </b>
            </div>
          ))}
      <div className="split">
        <button disabled={!page} className="link" onClick={() => set(page - 1)}>
          Новее
        </button>
        <button
          className="link"
          disabled={!r.data || r.data.total <= (page + 1) * 20}
          onClick={() => set(page + 1)}
        >
          Раньше
        </button>
      </div>
    </div>
  );
}
