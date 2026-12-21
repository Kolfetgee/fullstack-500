import { categories } from "./model";
import { useState } from "react";
import { CheckCircle, Link2, Search } from "lucide-react";
import type { Context } from "./Controls";
import { gameURL, useRead } from "./api/game";
import { rub, type Page } from "./model";
import { Pager, Empty } from "./Management";
interface Op {
  id: string;
  seq_no: number;
  store_id: string | null;
  game_day: number;
  operation_type: string;
  summary: string;
  total_units_delta: number;
  business_cash_delta: string;
  owner_wallet_delta: string;
  inventory_cost_delta: string;
  business_cash_after: string;
}
interface Linked {
  operation: Op;
  ledger_entries: {
    id: string;
    description: string;
    entry_type: string;
    amount: string;
    balance_after: string;
  }[];
  inventory_movements: {
    id: string;
    product_id: number;
    quantity_delta: number;
    balance_after_qty: number;
    total_cost: string;
    line_revenue: string | null;
  }[];
  purchase_order: {
    total_amount: string;
    status: string;
    items: {
      product_id: number;
      requested_qty: number;
      fulfilled_qty: number;
      line_total: string;
    }[];
  } | null;
  owner_wallet_transaction: {
    amount: string;
    wallet_balance_after: string;
    note: string;
  } | null;
}
interface Audit {
  status: string;
  checks: Record<string, { delta: string | number; passed: boolean }>;
}
const kinds: Record<string, string> = {
  INITIAL_CAPITAL: "Старт",
  SALE: "Продажа",
  PURCHASE: "Поставка",
  AUTO_PURCHASE: "Автозакупка",
  SPOILAGE: "Порча",
  OPEX: "Расходы",
  UPGRADE: "Расширение",
  STORE_OPENING: "Открытие",
  OWNER_WITHDRAWAL: "Кошелёк",
};
const names: Record<string, string> = {
  business_cash_vs_ledger: "Касса и проводки",
  owner_wallet_vs_transactions: "Кошелёк и переводы",
  inventory_qty_vs_movements: "Остатки и движения",
  inventory_carrying_value_vs_movements: "Стоимость запасов",
  reports_revenue_vs_ledger_sales: "Выручка и продажи",
  equity_equation_check: "Уравнение капитала",
};
function Links({
  c,
  id,
  close,
}: {
  c: Context;
  id: string;
  close: () => void;
}) {
  const { data: d, isError } = useRead<Linked>(
    gameURL(c.g.id) + "/operations/" + id,
    c.g.version,
  );
  const item = (n: number) => c.catalog.products.find((p) => p.id === n)?.name;
  if (!d) return isError ? <Empty error /> : <p>Загрузка…</p>;
  const w = d.owner_wallet_transaction,
    po = d.purchase_order;
  return (
    <div className="hint info stack links">
      <div className="split">
        <h3>Деньги ↔ Склад · День {d.operation.game_day}</h3>
        <button className="link" onClick={close}>
          Свернуть
        </button>
      </div>
      <div>
        {d.ledger_entries.map((e) => (
          <div key={e.id} className="split fact">
            <span>
              {e.description} · {rub(e.amount)}
            </span>
            <b>Касса {rub(e.balance_after)}</b>
          </div>
        ))}
        {!d.ledger_entries.length && <p>Движения кассы не было.</p>}
        {w && (
          <p>
            В кошелёк {rub(w.amount)} · Остаток {rub(w.wallet_balance_after)} ·{" "}
            {w.note}
          </p>
        )}
        {d.inventory_movements.map((m) => (
          <div key={m.id} className="fact">
            <b>
              {item(m.product_id)} · {m.quantity_delta} шт. →{" "}
              {m.balance_after_qty} шт.
            </b>
            <p>
              Учётная стоимость {rub(m.total_cost)}{" "}
              {m.line_revenue && "· Выручка " + rub(m.line_revenue)}
            </p>
          </div>
        ))}
        {po && (
          <>
            <b>Заказ на {rub(po.total_amount)}</b>
            {po.items.map((i) => (
              <p key={i.product_id}>
                {item(i.product_id)} · {i.fulfilled_qty} из {i.requested_qty}{" "}
                шт. · {rub(i.line_total)}
              </p>
            ))}
          </>
        )}
      </div>
    </div>
  );
}
export function Journal({ c }: { c: Context }) {
  const { g, catalog } = c;
  const [filters, set] = useState<Record<string, string>>({}),
    [page, move] = useState(0),
    [id, show] = useState("");
  const update = (k: string, v: string) => {
    set({ ...filters, [k]: v });
    move(0);
    show("");
  };
  const params = new URLSearchParams(
    Object.entries(filters).filter(([, v]) => !!v),
  );
  const valid = !(
    filters.day_from &&
    filters.day_to &&
    +filters.day_from > +filters.day_to
  );
  const ops = useRead<Page<Op>>(
    valid
      ? gameURL(g.id) +
          "/operations?limit=20&offset=" +
          page * 20 +
          "&" +
          params
      : "",
    g.version,
  );
  const audit = useRead<Audit>(
    gameURL(g.id) + "/audit/reconciliation",
    g.version,
  );
  const match = audit.data?.status === "MATCH";
  const fields = (k: string) => ({
    value: filters[k] || "",
    onChange: (e: { target: { value: string } }) => update(k, e.target.value),
  });
  return (
    <>
      <details className={"hint " + (match ? "info" : audit.data ? "bad" : "")}>
        <summary>
          {match && <CheckCircle />}
          {audit.data
            ? (match ? "Сверка сети пройдена" : "Обнаружено расхождение") +
              " · " +
              audit.data.status
            : audit.isError
              ? "Ошибка сверки"
              : "Сверяем журналы…"}
        </summary>
        <p>Проверяется вся игра независимо от фильтров.</p>
        {Object.entries(audit.data?.checks || {}).map(([k, a]) => (
          <div key={k} className="split fact">
            <span>{names[k] || k}</span>
            <b>
              {a.passed ? "✓" : "!"} Δ {a.delta}
            </b>
          </div>
        ))}
      </details>
      <div className="line">
        <Search />
        <input
          aria-label="Товар, покупатель, операция"
          placeholder="Товар, покупатель, операция"
          {...fields("q")}
        />
        <select aria-label="Тип операции" {...fields("type")}>
          <option value="">Все типы</option>
          {Object.entries(kinds).map(([k, n]) => (
            <option key={k} value={k}>
              {n}
            </option>
          ))}
        </select>
      </div>
      <details>
        <summary>Фильтры по дням, точкам и товарам</summary>
        <div className="pair filters">
          <label>
            С дня
            <input type="number" min={1} {...fields("day_from")} />
          </label>
          <label>
            По день
            <input type="number" min={1} {...fields("day_to")} />
          </label>
          <select aria-label="Точка" {...fields("store_id")}>
            <option value="">Все точки</option>
            {g.stores.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>
          <select aria-label="Товар" {...fields("product_id")}>
            <option value="">Все товары</option>
            {catalog.products.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
          <select aria-label="Категория" {...fields("category")}>
            <option value="">Все категории</option>
            {catalog.categories.map((v) => (
              <option key={v} value={v}>
                {categories[v] || v}
              </option>
            ))}
          </select>
          <button
            className="link"
            onClick={() => {
              set({});
              move(0);
              show("");
            }}
          >
            Сбросить фильтры
          </button>
        </div>
      </details>
      {!valid ? (
        <p className="negative">Проверьте границы периода</p>
      ) : ops.isError ? (
        <Empty error />
      ) : !ops.data ? (
        "Загрузка…"
      ) : (
        <>
          <div className="split">
            <h3>Операций · {ops.data.total}</h3>
            <Pager
              page={page}
              total={ops.data.total}
              set={(n) => {
                show("");
                move(n);
              }}
            />
          </div>
          {id && <Links id={id} c={c} close={() => show("")} />}
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  {[
                    "День · Тип",
                    "Точка · Событие",
                    "Касса Δ",
                    "Кошелёк Δ",
                    "Склад Δ",
                    "Шт.",
                    "После",
                    "Связи",
                  ].map((h) => (
                    <th key={h}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {ops.data.items.map((o) => (
                  <tr key={o.id} className={id === o.id ? "selected" : ""}>
                    <td>
                      {o.game_day} · {kinds[o.operation_type]}
                    </td>
                    <td data-title="Событие">
                      {g.stores.find((s) => s.id === o.store_id)?.name ||
                        "Сеть"}
                      <small>{o.summary}</small>
                    </td>
                    <td data-title="Касса Δ">{rub(o.business_cash_delta)}</td>
                    <td data-title="Кошелёк Δ">{rub(o.owner_wallet_delta)}</td>
                    <td data-title="Склад Δ">{rub(o.inventory_cost_delta)}</td>
                    <td data-title="Шт.">{o.total_units_delta}</td>
                    <td data-title="В кассе">{rub(o.business_cash_after)}</td>
                    <td>
                      <button
                        className="icon"
                        aria-label="Связи операции"
                        aria-pressed={id === o.id}
                        onClick={(e) => {
                          show(o.id === id ? "" : o.id);
                          const el = e.currentTarget.closest(".office");
                          requestAnimationFrame(() =>
                            el
                              ?.querySelector(".links, .scroll")
                              ?.scrollIntoView({ block: "center" }),
                          );
                        }}
                      >
                        <Link2 />
                        <span className="mobile">Связи операции</span>
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {ops.data.total === 0 && <p>По этим условиям операций нет.</p>}
        </>
      )}
    </>
  );
}
