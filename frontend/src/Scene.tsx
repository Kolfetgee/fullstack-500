import { useLayoutEffect, useRef, type CSSProperties } from "react";
import { Truck, RefreshCw, Star, Warehouse } from "lucide-react";
import { ProductArt, Character, Plant, label } from "./Art";
import {
  decimal,
  fill,
  rub,
  type Shop,
  type Result,
  type Replay,
  type Delivery,
} from "./model";
import "./scene.css";
export interface Effect {
  kind: string;
  result: Result;
  shop: string;
  time: number;
}
function Actors({ data }: { data: Replay }) {
  const ref = useRef<HTMLDivElement>(null);
  const actors = [
    ...data.visits.slice(0, 4).map((v) => ({
      p: v.items[0]?.product_id,
      label: v.actor_label,
      bubble: "+ ₽",
    })),
    ...data.reactions.slice(0, 2).map((r) => ({
      p: r.product_id,
      label: r.reaction,
      bubble: r.reaction === "STOCKOUT" ? "∅" : "₽!",
    })),
  ];
  useLayoutEffect(() => {
    const el = ref.current!;
    const place = el.getBoundingClientRect();
    for (const child of el.children) {
      const target = el
        .closest(".shop")!
        .querySelector('[data-pid="' + child.getAttribute("data-target") + '"]')
        ?.getBoundingClientRect();
      if (!target) continue;
      const c = child as HTMLElement;
      c.style.setProperty(
        "--x",
        target.left + target.width * 0.52 - place.left + "px",
      );
      c.style.setProperty(
        "--y",
        target.top + target.height * 0.45 - place.top + "px",
      );
    }
  }, [data]);
  return (
    <div ref={ref} className="actors">
      {actors.map((a, i) => (
        <div
          className="actor"
          key={i}
          data-target={a.p}
          style={
            {
              animationDelay: i * 0.44 + "s",
              "--delay": i * 0.44 + "s",
            } as CSSProperties
          }
        >
          <Character n={i + 1} />
          <b title={a.label}>{a.bubble}</b>
        </div>
      ))}
    </div>
  );
}
function DeliveryVan({ delivery }: { delivery: Delivery }) {
  const count = delivery.items.reduce((s, i) => s + i.fulfilled_qty, 0);
  return count > 0 ? (
    <div className="van">
      <Truck size={60} fill="var(--brass)" />
      <b>+{count} ед.</b>
    </div>
  ) : null;
}
function Backdrop({ tier }: { tier: number }) {
  return (
    <>
      <svg
        className="sky"
        viewBox="0 0 900 390"
        preserveAspectRatio="xMidYMax slice"
        aria-hidden="true"
      >
        <path
          fill="#fffdf3"
          d="M79 118q8-22 33-16 20-42 61-8 22-4 38 24zM552 139q9-22 35-20 23-38 60-7 32-6 44 27Z"
        />
        {(
          [
            [0, 153, 124, "#d1a185"],
            [124, 176, 112, "#d8c7a6"],
            [236, 140, 157, "#adc3cd"],
            [393, 180, 118, "#e3b18d"],
            [511, 166, 121, "#a4bac4"],
            [632, 159, 165, "#dfc59e"],
            [797, 131, 110, "#ce9e89"],
          ] as const
        ).map(([x, y, w, c]) => (
          <g key={x} transform={`translate(${x} ${y - 56})`}>
            <path fill="#758897" d={`M18 1v-24h15v14L${w - 13} -9l17 12H-4Z`} />
            <rect width={w} height="270" fill={c} />
            <rect width={w} height="6" fill="#ffefd7" />
            {Array.from({ length: 12 }, (_, i) => (
              <g
                key={i}
                transform={`translate(${(((i % 3) + 0.5) * w) / 3 - 8} ${18 + Math.floor(i / 3) * 40})`}
              >
                <rect
                  width="17"
                  height="24"
                  fill={i === 5 ? "#fff0bb" : "#718ea1"}
                />
                <path
                  d="M0 7h17M8 7v17M-3 24h23"
                  stroke="#fff3dc"
                  strokeWidth="2"
                />
              </g>
            ))}
          </g>
        ))}
        {[32, 195, 474, 715, 875].map((x, i) => (
          <g key={x} transform={`translate(${x} ${188 + (i % 2) * 35})`}>
            <path
              fill="#74957b"
              d="M-25 41q-43-4-29-49 4-23 27-22 15-46 53-18 17 10 14 32 41 13 13 51-18 20-78 6Z"
            />
            <path
              fill="#a2b47b"
              d="M-52 7q-13-31 25-37 12-40 47-20 20 18-3 29-8 30-28 15-23 23-41 13"
            />
            <path
              d="M0 177V-11m0 44-22-29M0 50l27-45"
              stroke="#665952"
              strokeWidth="7"
              fill="none"
            />
          </g>
        ))}
      </svg>
      <div className="glass" />
      <div className="tiles" />
      <div className="awning">
        {Array.from({ length: 13 }, (_, i) => (
          <i key={i} />
        ))}
      </div>
      <div className="board">{tier === 1 ? "ЛАВКА" : "МАРКЕТ"}</div>
      <div className="light left" />
      <div className="light right" />
      <div className="enter">
        <span>ВХОД</span>
      </div>
      <div className="plant">
        <Plant />
      </div>
      <div className="cashier">
        <Character />
        <div className="counter">
          <i />
          <em>КАССА</em>
        </div>
      </div>
      <div className="idle">
        <Character n={1} />
      </div>
      <div className="idle second">
        <Character n={2} />
      </div>
    </>
  );
}
export function Scene({
  shop: s,
  pid,
  onShelf,
  effect,
}: {
  shop: Shop;
  pid: number;
  onShelf: (id: number) => void;
  effect?: Effect;
}) {
  const r = effect?.result;
  const replay = r?.scene_replay?.find((a) => a.store_id === s.id);
  const delivery =
    replay?.delivery ||
    (effect?.shop === s.id && r?.items ? (r as Delivery) : null);
  const amount =
    r?.store_reports?.[
      r.scene_replay?.findIndex((a) => a.store_id === s.id) ?? -1
    ]?.revenue;
  return (
    <section className="playfield" aria-label="Торговый зал">
      <div
        className={
          "shop tier" + s.tier + (effect?.kind === "upgrade" ? " improved" : "")
        }
        key={s.id + s.tier}
      >
        <Backdrop tier={s.tier} />
        <div className="shelves">
          {s.inventory.map((p) => {
            const k = p.product_id,
              n = fill(p),
              auto = p.auto_restock_enabled;
            const added = delivery?.items.find(
              (i) => i.product_id === k,
            )?.fulfilled_qty;
            const lost = replay?.spoilage?.[k]?.[0];
            return (
              <button
                key={k}
                className={
                  "slot " +
                  (pid === k ? "chosen " : "") +
                  (n === 0 ? "empty" : n <= 0.3 ? "low" : "")
                }
                data-pid={k}
                onClick={() => onShelf(k)}
                aria-label={p.name + ", остаток " + p.quantity}
                aria-pressed={pid === k}
              >
                <span className="rack">
                  <span className="pack">
                    {Array.from(
                      { length: p.quantity ? Math.min(5, p.quantity) : 1 },
                      (_, i) => (
                        <ProductArt key={i} kind={p.icon_key} />
                      ),
                    )}
                  </span>
                  <span className="beam">
                    <span>{label(p.icon_key)}</span>
                    <b title={rub(p.retail_price)}>{rub(p.retail_price)}</b>
                  </span>
                </span>
                <span className="unit">
                  {p.is_listed ? p.quantity + " шт." : "Снято"}
                </span>
                {auto && (
                  <span className="auto">
                    <RefreshCw size={10} /> AUTO
                  </span>
                )}
                {(!!added || !!lost) && (
                  <span key={effect?.time} className="float">
                    {!!added && "+" + added} {!!lost && "−" + lost + " порча"}
                  </span>
                )}
              </button>
            );
          })}
        </div>
        <div className="effects" key={effect?.time}>
          {replay && (
            <>
              <div className="sunset" />
              <Actors data={replay} />
            </>
          )}
          {delivery && <DeliveryVan delivery={delivery} />}
          {amount && Number(amount) > 0 && (
            <b className="proceeds">+{rub(amount)}</b>
          )}
        </div>
      </div>
      <div className="scene-foot">
        <span>
          <Warehouse />
          Склад{" "}
          <b>
            {s.storage_used} / {s.storage_capacity}
          </b>
        </span>
        <progress max={s.storage_capacity} value={s.storage_used} />
        <span>
          <Star fill="var(--brass)" />
          Репутация <b>{decimal(s.reputation)}</b>
        </span>
      </div>
    </section>
  );
}
