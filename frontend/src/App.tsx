import { useEffect, useRef, useState, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Store,
  ChartNoAxesCombined,
  ScrollText,
  Waypoints,
  Boxes,
  Sun,
  Wallet,
  Coins,
  ChevronRight,
  FastForward,
  BookOpen,
  ShoppingBasket,
  PackageOpen,
  MapPin,
  X,
  Save,
  Archive,
  Plus,
} from "lucide-react";
import {
  gameURL,
  api,
  start,
  command,
  selectGame,
  useRead,
  Failure,
} from "./api/game";
import { Office } from "./Management";
import { Scene, type Effect } from "./Scene";
import { Events, Shelf, Supply, type Context, type Run } from "./Controls";
import {
  rub,
  statuses,
  type Catalog,
  type Page,
  type Game,
  type Summary,
} from "./model";
export function Dialog({
  title,
  close,
  children,
}: {
  title: string;
  close: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current!;
    d.showModal();
    return () => d.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      onClick={(e) => {
        if (e.target === ref.current) close();
      }}
    >
      <div className="dialogBody">
        <div className="split dialogTitle">
          <h2>{title}</h2>
          <button className="icon" aria-label="Закрыть" onClick={close}>
            <X />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
}
function Saves({ c, load }: { c: Context; load: (id: string) => void }) {
  const { g, run, busy } = c;
  const [title, setTitle] = useState(g.name),
    [name, setName] = useState(""),
    [page, set] = useState(0);
  const saves = useRead<Page<Summary>>(
    "/games?include_archived=true&limit=20&offset=" + page * 20,
    g.version,
  );
  return (
    <div className="stack inner">
      <p>
        Состояние сохраняется на сервере после каждого действия. Ключ доступа
        хранится только в этом браузере. Очистка данных сайта лишит вас доступа
        к играм.
      </p>
      <form
        className="line"
        onSubmit={(e) => {
          e.preventDefault();
          run("/games", { name }, "new");
        }}
      >
        <input
          required
          maxLength={120}
          aria-label="Название новой игры"
          placeholder="Название новой игры"
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
        <button className="btn primary" disabled={!name.trim() || busy}>
          <Plus />
          Новая игра
        </button>
      </form>
      {g.status === "ACTIVE" && (
        <div className="line">
          <input
            aria-label="Название игры"
            maxLength={120}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />
          <button
            className="btn soft"
            disabled={busy || !title.trim() || title === g.name}
            onClick={() => run("", { name: title }, "rename", "PATCH")}
          >
            Переименовать
          </button>
          <button
            className="icon"
            disabled={busy}
            title="В архив"
            aria-label="В архив"
            onClick={() => {
              if (
                confirm(
                  "Перевести игру в архив навсегда? История останется доступной для чтения.",
                )
              )
                run("", {}, "archive", "DELETE");
            }}
          >
            <Archive />
          </button>
        </div>
      )}
      {saves.isError
        ? "Не удалось загрузить список"
        : saves.data?.items.map((i) => (
            <button
              key={i.id}
              className="split note"
              disabled={busy || i.id === g.id}
              onClick={() => load(i.id)}
            >
              <b>
                {i.name} · День {i.current_day}
              </b>
              <span>
                {statuses[i.status]} · {rub(i.business_cash_balance)}
              </span>
            </button>
          ))}
      <div className="split">
        <button disabled={!page} className="link" onClick={() => set(page - 1)}>
          Назад
        </button>
        <button
          disabled={!saves.data || saves.data.total <= (page + 1) * 20}
          className="link"
          onClick={() => set(page + 1)}
        >
          Дальше
        </button>
      </div>
    </div>
  );
}
const tabs = ["Полка", "Закупка", "События"];
const icons = [PackageOpen, ShoppingBasket, BookOpen];
export function App() {
  const client = useQueryClient();
  const current = useQuery({
    queryKey: ["session"],
    queryFn: start,
    staleTime: Infinity,
    retry: false,
  });
  const catalog = useRead<Catalog>("/catalog/reference", 0);
  const [sid, setSid] = useState(""),
    [pid, setPid] = useState(1),
    [tab, setTab] = useState(0),
    [drawer, show] = useState(false);
  const [panel, open] = useState(""),
    [notice, say] = useState(""),
    [error, fail] = useState("");
  const [effect, setEffect] = useState<Effect>(),
    [busy, lock] = useState(false);
  const guard = useRef(false);
  useEffect(() => {
    if (!notice) return;
    const t = setTimeout(() => say(""), 5200);
    return () => clearTimeout(t);
  }, [notice, effect]);
  useEffect(() => {
    const escape = (e: KeyboardEvent) => {
      if (e.key === "Escape") show(false);
    };
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, []);
  const g = current.data;
  if (current.isError || catalog.isError)
    return (
      <main className="boot">
        Не удалось открыть лавку. Проверьте подключение к API.
        <button className="btn primary" onClick={() => location.reload()}>
          Повторить
        </button>
      </main>
    );
  if (!g || !catalog.data)
    return (
      <main className="boot">
        <Store /> Открываем лавку…
      </main>
    );
  const s = g.stores.find((i) => i.id === sid) || g.stores[0],
    p = s.inventory.find((i) => i.product_id === pid) || s.inventory[0];
  const active = g.status === "ACTIVE";
  function close() {
    open("");
    show(false);
    fail("");
  }
  function select(id: string) {
    setSid(id);
    setPid(1);
    setTab(0);
    setEffect(undefined);
    close();
  }
  function inspect(pid: number) {
    setPid(pid);
    setTab(0);
    open("");
    show(true);
    fail("");
  }
  function manage(name: string) {
    show(false);
    fail("");
    open(name);
  }
  async function refresh(id: string) {
    const updated = await api<Game>(gameURL(id));
    selectGame(id);
    client.setQueryData(["session"], updated);
    return updated;
  }
  async function load(id: string) {
    if (guard.current) return;
    guard.current = true;
    lock(true);
    try {
      await refresh(id);
      select("");
      say("Игра открыта");
    } catch {
      fail("Не удалось открыть сохранение");
    } finally {
      lock(false);
      guard.current = false;
    }
  }
  const run: Run = async (path, data, kind, method = "POST") => {
    if (guard.current) return;
    guard.current = true;
    lock(true);
    fail("");
    say("");
    const fresh = kind === "new",
      del = method === "DELETE";
    try {
      const url = fresh
        ? path
        : gameURL(g.id) + path + (del ? "?expected_version=" + g.version : "");
      const result = await command(
        url,
        method,
        del
          ? undefined
          : fresh
            ? data
            : { ...data, expected_version: g.version },
      );
      const updated = await refresh(fresh ? result.id! : g.id);
      if (fresh || kind === "archive" || kind === "rename")
        client.removeQueries({
          predicate: (q) => String(q.queryKey[0]).startsWith("/games?"),
        });
      if (fresh) {
        select("");
        say("Новая игра открыта");
      } else {
        if (kind === "expand") select(result.store!.id);
        if (["upgrade", "withdraw", "archive", "reset"].includes(kind)) close();
        if (kind === "purchase" || kind === "shelf") {
          show(false);
          setTab(0);
        }
        setEffect({ kind, result, shop: s.id, time: Date.now() });
        const d = result.period_totals || result.consolidated_report;
        const messages: Record<string, string> = {
          shelf: "Настройки полки сохранены",
          purchase: "Поставка принята",
          upgrade: "Магазин расширен",
          expand: "Новая точка открыта",
          withdraw: "Деньги переведены в кошелёк",
          reset: "Адаптация сброшена",
          rename: "Название сохранено",
          reserve: "Резерв сохранён",
          archive: "Игра перенесена в архив",
        };
        say(
          d
            ? (result.days_simulated
                ? "Прошло дней — " + result.days_simulated
                : "День " + result.day_completed + " закрыт") +
                " · Продано " +
                d.units_sold +
                " шт. · Прибыль " +
                rub(d.net_profit)
            : messages[kind],
        );
      }
      if (updated.status !== "ACTIVE") close();
      return result;
    } catch (e) {
      const message =
        e instanceof Failure
          ? e.message
          : "Связь прервалась. Обновите страницу для проверки действия.";
      if (e instanceof Failure && e.code === "VERSION_CONFLICT")
        try {
          await refresh(g.id);
        } catch {
          fail("Состояние изменилось, но связь потеряна. Обновите страницу.");
          return;
        }
      fail(message);
    } finally {
      lock(false);
      guard.current = false;
    }
  };
  const ctx: Context = {
    g,
    s,
    catalog: catalog.data,
    run,
    busy: busy || !active,
    select,
    inspect,
  };
  const advance = (many: boolean) => {
    if (
      !g.stores.some((i) => i.storage_used) &&
      !confirm("Все склады пусты. Расходы будут списаны. Продолжить?")
    )
      return;
    run(many ? "/simulate" : "/advance-day", many ? { days: 7 } : {}, "day");
  };
  const actions = (
    <>
      <button
        className="btn advance"
        disabled={ctx.busy}
        onClick={() => advance(false)}
      >
        +1 день <ChevronRight />
      </button>
      <button
        className="btn week"
        disabled={ctx.busy}
        onClick={() => advance(true)}
      >
        <FastForward />7 дней
      </button>
    </>
  );
  const problem = error && (
    <button role="alert" className="error split" onClick={() => fail("")}>
      {error}
      <X />
    </button>
  );
  return (
    <main className="app">
      <header>
        <div className="bar">
          <button
            className="brand line"
            onClick={() => manage("Мои игры")}
            title="Мои игры"
          >
            <span className="logo">
              <Store />
            </span>
            <span>
              Своя лавка
              <small>
                {g.name === "Своя лавка" ? "От ларька до сети" : g.name}
              </small>
            </span>
          </button>
          <div className="kpi day">
            <Sun />
            <div>
              <small>День</small>
              <b data-testid="day">{g.current_day}</b>
            </div>
          </div>
          <div className="kpi">
            <Coins />
            <div>
              <small>Касса сети</small>
              <b data-testid="cash">{rub(g.business_cash_balance)}</b>
            </div>
          </div>
          <button
            className="kpi"
            aria-label="Открыть кошелёк"
            onClick={() => manage("Кошелёк")}
          >
            <Wallet />
            <div>
              <small>Кошелёк</small>
              <b>{rub(g.owner_wallet_balance)}</b>
            </div>
            {effect?.kind === "withdraw" && (
              <i key={effect.time} className="bill">
                ₽
              </i>
            )}
          </button>
          <div className="actions">{actions}</div>
        </div>
      </header>
      <div className="wrap">
        <nav className="split">
          <div className="location line">
            <MapPin />
            <select
              aria-label="Торговая точка"
              value={s.id}
              disabled={busy}
              onChange={(e) => select(e.target.value)}
            >
              {g.stores.map((i) => (
                <option key={i.id} value={i.id}>
                  {i.name}
                  {i.name.startsWith(i.tier_spec.name)
                    ? ""
                    : " · " + i.tier_spec.name}
                </option>
              ))}
            </select>
            <span>{s.location.name}</span>
          </div>
          <div className="line navlinks">
            <button className="link" onClick={() => manage("Сводка")}>
              <ChartNoAxesCombined />
              Сводка
            </button>
            <button className="link wide" onClick={() => manage("Склад")}>
              <Boxes />
              Склад
            </button>
            <button className="link wide" onClick={() => manage("Операции")}>
              <ScrollText />
              Операции
            </button>
            <button className="link growth" onClick={() => manage("Развитие")}>
              <Waypoints />
              Развитие
            </button>
            <button className="link" onClick={() => manage("Мои игры")}>
              <Save />
              Мои игры
            </button>
          </div>
        </nav>
        {!active && (
          <div className="hint split">
            <b>
              {statuses[g.status]} · {rub(g.total_owner_wealth)}
            </b>
            <button className="link" onClick={() => manage("Мои игры")}>
              Мои игры
            </button>
          </div>
        )}
        {!!g.consecutive_negative_cash_days && active && (
          <div className="error">
            Касса в минусе {g.consecutive_negative_cash_days} дн. из{" "}
            {g.victory.negative_days} до банкротства
          </div>
        )}
        <div className="layout">
          <Scene
            shop={s}
            pid={p.product_id}
            onShelf={inspect}
            effect={effect}
          />
          {drawer && <div className="shade" onClick={() => show(false)} />}
          <aside className={drawer ? "shown" : ""}>
            <div className="tabbar">
              {tabs.map((t, i) => {
                const Icon = icons[i];
                return (
                  <button
                    key={i}
                    aria-pressed={tab === i}
                    onClick={() => setTab(i)}
                  >
                    <Icon />
                    {t}
                  </button>
                );
              })}
              <button
                className="mobile icon"
                aria-label="Свернуть"
                onClick={() => show(false)}
              >
                <X />
              </button>
            </div>
            <section className="side" key={s.id + tab}>
              <fieldset disabled={!active && tab !== 2} className="controls">
                {tab === 0 ? (
                  <Shelf
                    key={p.product_id + "-" + g.version}
                    c={ctx}
                    p={p}
                    buy={() => setTab(1)}
                  />
                ) : tab === 1 ? (
                  <Supply c={ctx} key={g.version} />
                ) : (
                  <Events c={ctx} key={g.version} />
                )}
              </fieldset>
            </section>
          </aside>
        </div>
      </div>
      <footer>
        {actions}
        <button
          onClick={() => {
            setTab(1);
            show(true);
          }}
        >
          <ShoppingBasket />
          Закупка
        </button>
        <button onClick={() => manage("Кошелёк")}>
          <Wallet />
          Кошелёк
        </button>
        <button onClick={() => manage("Сводка")}>
          <ChartNoAxesCombined />
          Отчёты
        </button>
      </footer>
      {panel && (
        <Dialog key={panel} title={panel} close={close}>
          {problem}
          {panel === "Мои игры" ? (
            <Saves c={{ ...ctx, busy }} load={load} />
          ) : (
            <Office c={ctx} page={panel} open={manage} />
          )}
          {notice && (
            <p className="hint" role="status">
              {notice}
            </p>
          )}
        </Dialog>
      )}
      {!panel && (error || notice || busy) && (
        <div className="toast" role="status">
          {problem || (busy ? "Сохраняем…" : notice)}
        </div>
      )}
    </main>
  );
}
