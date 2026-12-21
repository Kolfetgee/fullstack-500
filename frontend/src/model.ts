export interface SKU {
  product_id: number;
  name: string;
  icon_key: string;
  sku_code: string;
  category: string;
  quantity: number;
  carrying_value: string;
  avg_unit_cost: string;
  retail_price: string;
  purchase_price: string;
  discount_rate: string;
  demand_index: string;
  perceived_ref_price: string;
  base_market_price: string;
  is_listed: boolean;
  auto_restock_enabled: boolean;
  reorder_point: number;
  reorder_quantity: number;
  stock_status: string;
  spoilage_rate_daily: string;
}
export interface Product {
  id: number;
  name: string;
  icon_key: string;
  min_store_tier: number;
  base_daily_demand: string;
  category: string;
}
export interface Tier {
  tier: number;
  name: string;
  storage_capacity: number;
  max_sku_slots: number;
  min_day_required: number;
  min_reputation_required: string;
  foot_traffic_mult: string;
  wholesale_discount_rate: string;
  daily_rent: string;
  daily_salary: string;
  daily_utilities: string;
}
export interface Catalog {
  products: Product[];
  location_templates: {
    id: number;
    name: string;
    traffic_mult: string;
    rent_mult: string;
    price_sensitivity_mult: string;
  }[];
  store_tiers: Tier[];
  categories: string[];
}
export interface Evaluation {
  allowed: boolean;
  refusals: { code: string; message: string }[];
  required_cash: string;
  cash_shortfall: string;
  target_tier: number;
  projected_network_discount_bonus?: string;
}
export interface Shop {
  id: string;
  name: string;
  tier: number;
  location: { name: string };
  storage_used: number;
  storage_capacity: number;
  inventory_value: string;
  reputation: string;
  inventory: SKU[];
  upgrade_evaluation: Evaluation | null;
  tier_spec: Tier;
}
export interface News {
  game_day: number;
  event_type: string;
  message: string;
  store_id: string | null;
  payload: { unmet_units?: number };
}
export interface Summary {
  id: string;
  name: string;
  status: string;
  version: number;
  current_day: number;
  business_cash_balance: string;
  owner_wallet_balance: string;
}
export interface Game extends Summary {
  min_cash_reserve: string;
  safe_withdrawable_amount: string;
  inventory_value: string;
  business_equity: string;
  total_owner_wealth: string;
  avg_reputation: string;
  total_withdrawn: string;
  consecutive_negative_cash_days: number;
  consecutive_profitable_days: number;
  network_discount_bonus: string;
  victory: {
    stores: number;
    wealth: string;
    reputation: string;
    profitable_days: number;
    negative_days: number;
  };
  stores: Shop[];
  recent_events: News[];
  open_evaluations: Evaluation[];
}
export interface Day {
  game_day: number;
  revenue: string;
  cogs: string;
  gross_profit: string;
  spoilage_loss: string;
  opex_total: string;
  net_profit: string;
  purchases_cash_out: string;
  capex_cash_out: string;
  owner_withdrawals_out: string;
  net_cash_flow: string;
  business_cash_end: string;
  owner_wallet_end: string;
  inventory_value_end: string;
  business_equity_end: string;
  total_owner_wealth_end: string;
  units_sold: number;
  lost_demand_units: number;
  reputation_end: string;
}
export interface Metric {
  product_id: number;
  demanded_qty: number;
  sold_qty: number;
  lost_demand_qty: number;
  spoiled_qty: number;
  revenue: string;
  cogs: string;
  demand_factors_json: {
    is_listed: boolean;
    factors: Record<string, string>;
    explanation: {
      demand_index_after: string;
      demand_index_before: string;
      ref_price_after: string;
    };
    price_cutoff_triggered: boolean;
    conservation: {
      primary_demand_qty: number;
      primary_unmet_qty: number;
      spillover_in_qty: number;
      spillover_out_qty: number;
    };
  };
}
export interface Delivery {
  items: { product_id: number; fulfilled_qty: number }[];
  total_amount: string;
}
export interface Replay {
  store_id: string;
  visits: {
    actor_label: string;
    items: { product_id: number; quantity: number }[];
  }[];
  reactions: { reaction: string; product_id: number; unmet_units: number }[];
  delivery: Delivery | null;
  spoilage: Record<string, [number, string]>;
}
export interface Result extends Partial<Delivery> {
  id?: string;
  store?: Shop;
  scene_replay?: Replay[];
  consolidated_report?: Day;
  store_reports?: Day[];
  days_simulated?: number;
  period_totals?: Day;
  end_day?: number;
  day_completed?: number;
}
export interface Page<T> {
  items: T[];
  total: number;
}
export const statuses: Record<string, string> = {
  ACTIVE: "Игра идёт",
  ARCHIVED: "В архиве",
  WON: "Победа!",
  BANKRUPT: "Банкротство",
};
export const cents = (value: string) => {
  const [w, f = ""] = value.replace(",", ".").replace(/^-/, "").split(".");
  return (
    (BigInt(w) * 100n + BigInt(f.padEnd(2, "0").slice(0, 2))) *
    (value.startsWith("-") ? -1n : 1n)
  );
};
export const amount = (n: bigint) => {
  const a = n < 0n ? -n : n;
  return (
    (n < 0n ? "-" : "") +
    String(a / 100n) +
    "." +
    String(a % 100n).padStart(2, "0")
  );
};
export const rub = (v: string | bigint) => {
  const [w, f] = amount(typeof v === "bigint" ? v : cents(v)).split(".");
  return (
    BigInt(w)
      .toLocaleString("ru-RU")
      .replace(/^0$/, w === "-0" ? "-0" : "0") +
    (f === "00" ? "" : "," + f) +
    " ₽"
  );
};
export const pct = (n: string | number) =>
  (100 * Number(n)).toLocaleString("ru-RU", { maximumFractionDigits: 2 }) + "%";
export const decimal = (n: string) =>
  Number(n).toLocaleString("ru-RU", { maximumFractionDigits: 4 });
export const sum = (...v: string[]) => v.reduce((n, x) => n + cents(x), 0n);
export function fill(p: SKU) {
  return Math.min(1, p.quantity / Math.max(1, p.reorder_quantity));
}
export function basket(stock: SKU[], q: Record<number, number>) {
  const items = stock
    .map((i) => ({ product_id: i.product_id, quantity: q[i.product_id] || 0 }))
    .filter((i) => i.quantity > 0);
  const cost = stock.reduce(
    (n, i) => n + cents(i.purchase_price) * BigInt(q[i.product_id] || 0),
    0n,
  );
  return { items, cost, units: items.reduce((n, i) => n + i.quantity, 0) };
}

export const categories: Record<string, string> = {
  BAKERY: "Выпечка",
  BEVERAGES: "Напитки",
  DAIRY: "Молочные продукты",
  SNACKS: "Снеки",
};
