import { useState } from "react";
import {
  LineChart,
  Line,
  Tooltip,
  ResponsiveContainer,
  Legend,
  XAxis,
  YAxis,
  CartesianGrid,
} from "recharts";
import { type Context, storeURL } from "./Controls";
import { gameURL, useRead } from "./api/game";
import {
  type Page,
  type Day,
  type Metric,
  decimal,
  cents,
  rub,
  pct,
} from "./model";
import { Empty, Field } from "./Management";
import { label } from "./Art";
const options = ["Деньги", "Спрос", "Потери", "Репутация", "Оборот"];
const axes = [
  ["Выручка", "Прибыль"],
  ["Спрос", "Продано"],
  ["Упущено, %"],
  ["Репутация"],
  ["Обороты"],
];
export default function Analytics({ c }: { c: Context }) {
  const { g, s, run, busy } = c;
  const [mode, pick] = useState(0),
    [chosen, set] = useState(g.current_day - 1),
    [pid, track] = useState(1);
  const [all, entire] = useState(false),
    [rep, reset] = useState(false);
  const base = gameURL(g.id) + "/reports/daily";
  const history = useRead<Page<Day>>(
    base + "?limit=200&store_id=" + s.id,
    g.version,
  );
  const metrics = useRead<Page<Metric>>(
    chosen ? base + "/" + chosen + "/products?store_id=" + s.id : "",
    g.version,
  );
  const rows = history.data?.items || [];
  const values = rows
    .slice()
    .reverse()
    .map((d, i, arr) => {
      const demand = d.units_sold + d.lost_demand_units;
      const prev = arr[i - 1]?.inventory_value_end;
      const avg2 = prev ? cents(prev) + cents(d.inventory_value_end) : 0n;
      return {
        day: d.game_day,
        Выручка: Number(cents(d.revenue)),
        Прибыль: Number(cents(d.net_profit)),
        Спрос: demand,
        Продано: d.units_sold,
        "Упущено, %": demand
          ? +((d.lost_demand_units * 100) / demand).toFixed(2)
          : null,
        Репутация: +d.reputation_end,
        Обороты: avg2 ? Number((cents(d.cogs) * 2000n) / avg2) / 1000 : null,
      };
    });
  const names = axes[mode];
  const m = metrics.data?.items.find((i) => i.product_id === pid),
    f = m?.demand_factors_json;
  const product = (id: number) => s.inventory.find((i) => i.product_id === id)!;
  return (
    <>
      <div className="split">
        <h3>
          {s.name} · Последние {rows.length} дн.
        </h3>
        <select
          value={mode}
          aria-label="График"
          onChange={(e) => pick(+e.target.value)}
        >
          {options.map((n, i) => (
            <option key={i} value={i}>
              {n}
            </option>
          ))}
        </select>
      </div>
      {!rows.length ? (
        <Empty error={history.isError} />
      ) : (
        <>
          <div className="graph">
            <ResponsiveContainer width="100%" height={230} minWidth={0}>
              <LineChart
                data={values}
                margin={{ top: 10, right: 14, left: 0, bottom: 0 }}
              >
                <CartesianGrid vertical={false} stroke="var(--line)" />
                <XAxis
                  stroke="var(--muted)"
                  dataKey="day"
                  tickLine={false}
                  fontSize={12}
                  minTickGap={20}
                />
                <YAxis
                  stroke="var(--muted)"
                  width={80}
                  fontSize={11}
                  tickFormatter={(v) =>
                    mode === 0 ? rub(BigInt(Math.round(v))) : v
                  }
                />
                <Tooltip
                  formatter={(v) =>
                    mode === 0 ? rub(BigInt(String(v))) : String(v)
                  }
                  labelFormatter={(v) => "День " + v}
                />
                <Legend />
                {names.map((n, i) => (
                  <Line
                    key={n}
                    type="linear"
                    dataKey={n}
                    stroke={i ? "var(--cherry)" : "var(--enamel)"}
                    strokeDasharray={i ? "7 4" : undefined}
                    strokeWidth={3}
                    dot={values.length < 40}
                    isAnimationActive={false}
                  />
                ))}
              </LineChart>
            </ResponsiveContainer>
          </div>
          <p>
            {
              [
                "Выручка и чистая прибыль точки после ежедневных расходов.",
                "Обслуженный и упущенный спрос в единицах с учётом замен.",
                "Доля упущенных единиц в сумме продаж и потерь, включая отказы из-за цены.",
                "Оценка точки на конец каждого дня.",
                "Себестоимость продаж за день, делённая на среднюю стоимость остатков двух соседних закрытий. Данные доступны со второго дня при ненулевом среднем запасе.",
              ][mode]
            }
          </p>
          <div className="split">
            <h3>Продажи и дефицит</h3>
            <select
              aria-label="День анализа"
              value={chosen}
              onChange={(e) => set(+e.target.value)}
            >
              {rows.map((d) => (
                <option key={d.game_day} value={d.game_day}>
                  День {d.game_day}
                </option>
              ))}
            </select>
          </div>
          {metrics.isError ? (
            <Empty error />
          ) : (
            metrics.data && (
              <>
                <p>
                  Доля позиций с нехваткой товара среди выставленных позиций со
                  спросом — {stockouts(metrics.data.items)}. Нажмите на товар,
                  чтобы узнать причины. Продажи включают покупателей, которые
                  перешли с других полок.
                </p>
                <div className="scroll">
                  <table>
                    <thead>
                      <tr>
                        {[
                          "Товар",
                          "До замен",
                          "Продано",
                          "Упущено",
                          "Порча",
                          "Выручка",
                          "Себестоимость",
                        ].map((h) => (
                          <th key={h}>{h}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {metrics.data.items.map((i) => (
                        <tr
                          key={i.product_id}
                          className={pid === i.product_id ? "selected" : ""}
                        >
                          <td>
                            <button
                              className="link"
                              onClick={() => track(i.product_id)}
                            >
                              {label(product(i.product_id).icon_key)}
                            </button>
                          </td>
                          <td data-title="До замен">{i.demanded_qty}</td>
                          <td data-title="Продано">{i.sold_qty}</td>
                          <td data-title="Упущено">{i.lost_demand_qty}</td>
                          <td data-title="Порча">{i.spoiled_qty}</td>
                          <td data-title="Выручка">{rub(i.revenue)}</td>
                          <td data-title="Себестоимость">{rub(i.cogs)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {f && (
                  <div className="hint info">
                    <h3>
                      {product(pid).name} · День {chosen}
                    </h3>
                    <Field name="Индекс спроса">
                      {decimal(f.explanation.demand_index_before)} →{" "}
                      {decimal(f.explanation.demand_index_after)}
                    </Field>
                    <Field name="Ожидаемая цена">
                      {rub(f.explanation.ref_price_after)}
                    </Field>
                    <p>
                      {f.price_cutoff_triggered
                        ? "Цена выше порога покупателя. "
                        : ""}
                      Цена ×{decimal(f.factors.price_mult)}, календарь ×
                      {decimal(f.factors.calendar_mult)}, репутация ×
                      {decimal(f.factors.reputation_mult)}, случайный фактор ×
                      {decimal(f.factors.noise_mult)}. Спрос до замен{" "}
                      {f.conservation.primary_demand_qty} шт., из них без товара{" "}
                      {f.conservation.primary_unmet_qty}. Пришло с других полок{" "}
                      {f.conservation.spillover_in_qty}, ушло{" "}
                      {f.conservation.spillover_out_qty}.
                    </p>
                  </div>
                )}
              </>
            )
          )}
        </>
      )}
      <details>
        <summary>Сброс адаптации</summary>
        <div className="stack reset">
          <select
            aria-label="Сбросить спрос"
            value={pid}
            onChange={(e) => track(+e.target.value)}
            disabled={all}
          >
            {s.inventory.map((i) => (
              <option key={i.product_id} value={i.product_id}>
                {i.name}
              </option>
            ))}
          </select>
          <label className="line">
            <input
              type="checkbox"
              checked={all}
              onChange={(e) => entire(e.target.checked)}
            />
            Весь ассортимент точки
          </label>
          <label className="line">
            <input
              type="checkbox"
              checked={rep}
              onChange={(e) => reset(e.target.checked)}
            />
            Также сбросить репутацию точки
          </label>
          <p>
            Сброс вернёт исходные ориентиры спроса. История продаж, кошелёк и
            остатки сохранятся.
          </p>
          <button
            className="btn soft"
            disabled={busy}
            onClick={() => {
              if (confirm("Сбросить адаптацию? Действие необратимо."))
                run(
                  storeURL(s) + "/demand-reset",
                  {
                    scope: all ? "STORE" : "PRODUCTS",
                    product_ids: all ? undefined : [pid],
                    reset_reputation: rep,
                  },
                  "reset",
                );
            }}
          >
            Подтвердить сброс
          </button>
        </div>
      </details>
    </>
  );
}
function stockouts(rows: Metric[]) {
  const offered = rows.filter(
    (i) =>
      i.demand_factors_json.is_listed &&
      i.demand_factors_json.conservation.primary_demand_qty > 0,
  );
  return offered.length
    ? pct(
        offered.filter(
          (i) =>
            !i.demand_factors_json.price_cutoff_triggered &&
            i.demand_factors_json.conservation.primary_unmet_qty > 0,
        ).length / offered.length,
      )
    : "нет данных";
}
