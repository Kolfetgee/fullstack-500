// All shop graphics use a small local vector vocabulary. No external assets or requests.
const packs: Record<string, [string, string, string]> = {
  water_bottle: ["Вода", "#89c1d9", "#265284"],
  soda_can: ["Лимонад", "#f5ba40", "#bd3a2f"],
  bread_loaf: ["Батон", "#d88c45", "#9b4524"],
  sweet_bun: ["Булочка", "#e7af65", "#9b4b2b"],
  chips_bag: ["Чипсы", "#d14439", "#f4c354"],
  chocolate_bar: ["Шоколад", "#82506a", "#432c3c"],
  coffee_pack: ["Кофе", "#8f5a46", "#3d3130"],
  milk_carton: ["Молоко", "#fffcf3", "#2e5897"],
  yogurt_cup: ["Йогурт", "#eba0aa", "#b82e50"],
  cheese_wedge: ["Сыр", "#f5c056", "#c37a27"],
  croissant: ["Круассан", "#e7a654", "#984821"],
  nuts_pack: ["Орехи", "#668970", "#2b5345"],
};
export const label = (k: string) => packs[k]?.[0] || k;
export function ProductArt({ kind: k }: { kind: string }) {
  const [, a, b] = packs[k] || packs.nuts_pack;
  let shape;
  switch (k) {
    case "water_bottle":
      shape = (
        <>
          <path
            fill={a}
            d="M17 7h10v7q8 6 8 13v28q0 5-6 5H15q-6 0-6-5V27q0-7 8-13Z"
          />
          <rect x="15" y="3" width="14" height="7" rx="2" fill={b} />
          <path fill="#fffefa" d="M9 29h26v17H9z" />
          <path fill={b} stroke="none" d="M22 30q-11 13 0 14 11-2 0-14" />
          <path stroke="white" opacity=".8" d="M19 18l-5 7m0 25v5" />
        </>
      );
      break;
    case "soda_can":
      shape = (
        <>
          <rect x="7" y="10" width="30" height="50" rx="6" fill={a} />
          <path fill={b} d="M7 39l30-19v15L7 53z" />
          <circle cx="22" cy="35" r="10" fill="#fffbf0" />
          <path stroke={a} d="M15 35h14m-7-7v14m-5-12 10 10m0-10-10 10" />
          <path fill="#e0e1dc" d="M9 8h26v5H9zm0 48h26v4H9z" />
          <path stroke="#fffbe8" d="M12 17v12" />
        </>
      );
      break;
    case "croissant":
      shape = (
        <g fill={a}>
          <path d="M8 34Q-2 42 4 57l11-12h14l11 12q6-17-5-24Z" />
          <path d="M4 40Q4 28 17 26l4 15-11 7Zm36 0q0-12-13-14l-4 15 11 7Z" />
          <path d="M12 27q10-8 20 0l-6 17q-4 3-8 0Z" />
          <path
            d="M17 29q5-3 10 0M8 36l3-4m23 0 3 4"
            stroke="#ffe2a5"
            strokeWidth="3"
          />
        </g>
      );
      break;
    case "coffee_pack":
      shape = (
        <g fill={a}>
          <path d="M9 10h26l5 47H4Z" />
          <path fill={b} d="M9 6h26v7H9zM5 51h34v7H5z" />
          <path fill="#f3deba" d="M7 22h23v10q0 11-11 11T7 32Z" />
          <path d="M30 25q13-2 7 8-2 3-8 3" fill="none" />
          <path d="M11 27h15" stroke={b} />
        </g>
      );
      break;
    case "chocolate_bar":
      shape = (
        <g>
          <rect x="7" y="6" width="30" height="54" rx="2" fill={a} />
          <path fill="#eac799" d="M7 6h30v6H7zm0 48h30v6H7z" />
          <path fill={b} d="M7 22l30-6v26L7 48Z" />
          <path
            fill="#80432d"
            stroke="#f5d399"
            d="M14 25h16v15H14zM22 25v15m-8-7h16"
          />
        </g>
      );
      break;
    case "bread_loaf":
    case "sweet_bun":
      shape = (
        <g
          transform={
            k === "bread_loaf"
              ? "rotate(17 22 32)"
              : "translate(0 11) scale(1 .82)"
          }
        >
          <rect
            x={k === "bread_loaf" ? 7 : 2}
            y={k === "bread_loaf" ? 5 : 20}
            width={k === "bread_loaf" ? 30 : 40}
            height={k === "bread_loaf" ? 55 : 40}
            rx="15"
            fill={a}
          />
          <path
            stroke={b}
            strokeWidth="4"
            d={
              k === "bread_loaf"
                ? "M12 16l12 6m-12 5 12 6m-12 5 12 6"
                : "M9 46c-5-20 23-26 24-8s-21 16-17 4q2-9 10-2"
            }
          />
          <path
            stroke="#ffde9c"
            strokeWidth="4"
            d={
              k === "bread_loaf"
                ? "M14 13l11 6m-11 5 11 6m-11 5 11 6"
                : "M6 38q3-14 17-14"
            }
          />
        </g>
      );
      break;
    case "milk_carton":
      shape = (
        <>
          <path fill={a} d="M10 15l6-9h19l4 10v43H8z" />
          <path fill={b} d="M9 29h30v18H9zM15 6V3h20v4z" />
          <path stroke="white" strokeWidth="4" d="M15 43V33l8 7 8-7v10" />
          <path fill="#9fbbd1" d="M31 16h8v43h-8z" />
        </>
      );
      break;
    case "yogurt_cup":
      shape = (
        <>
          <path fill="#fffbf0" d="M5 19h34l-5 40H10z" />
          <path fill={a} d="M7 28h30l-3 22H10z" />
          <path fill={b} d="M2 14h40v7H2z" />
          <circle fill={b} cx="22" cy="40" r="7" />
          <path stroke="#27673f" d="M22 34l5-6" />
        </>
      );
      break;
    case "cheese_wedge":
      shape = (
        <>
          <path fill={a} d="M2 26l32-12 8 10v33H2z" />
          <path fill="#ffe699" d="M2 26l32-12 8 10z" />
          {[10, 22, 32].map((x, i) => (
            <circle key={x} cx={x} cy={34 + (i % 2) * 13} r="4" fill={b} />
          ))}
        </>
      );
      break;
    default:
      shape = (
        <>
          <path fill={a} d="M4 5h36l-3 27 3 28H4l3-28z" />
          <path stroke={b} strokeWidth="4" d="M8 11h28M8 54h28" />
          <path stroke="#fffbf0" d="M11 16l-1 8" />
          <ellipse fill={b} cx="22" cy="33" rx="14" ry="12" />
          {k === "chips_bag" ? (
            <path fill="#fff1a6" d="M13 34q12-19 18-3-7 12-18 3Z" />
          ) : (
            <path
              fill="#ecc189"
              d="M14 34c2-17 21-6 14 4q-10 9-14-4zm3 5 10-12"
            />
          )}
        </>
      );
  }
  return (
    <svg
      viewBox="0 0 44 64"
      aria-hidden="true"
      fill="none"
      stroke="#372f36"
      strokeWidth="2"
      strokeLinejoin="round"
      strokeLinecap="round"
    >
      {shape}
    </svg>
  );
}
export function Character({ n = 0 }: { n?: number }) {
  const shirt = ["#b63042", "#d89942", "#58779c", "#648568"][n % 4],
    skin = ["#f1b687", "#a66247", "#e59e72", "#f6c697"][n % 4];
  return (
    <svg
      viewBox="0 0 80 114"
      aria-hidden="true"
      stroke="#382c33"
      strokeWidth="3"
      strokeLinejoin="round"
    >
      <ellipse
        cx="40"
        cy="105"
        rx="36"
        ry="8"
        fill="#2b2638"
        opacity=".23"
        stroke="none"
      />
      <g className="steps">
        <path fill="#364151" d="M23 76h33v25H43l-4-16-3 16H23z" />
        <path fill="#faedd2" d="M21 98h15v7H19zm22 0h15l5 7H43z" />
      </g>
      <path
        fill={shirt}
        d="M24 50q16-10 33 0l11 25-11 5-2-10v14H23V69l-4 9-10-6z"
      />
      <path stroke="#fff9e7" fill="none" d="M29 52v30m18-30v30M29 64h18" />
      <circle cx="13" cy="76" r="6" fill={skin} />
      <circle cx="65" cy="78" r="6" fill={skin} />
      <g className="head">
        <path fill={skin} d="M16 23h48v16q-1 17-22 17T16 39z" />
        <path
          fill={n % 2 ? "#432a27" : "#764431"}
          d="M13 38Q0 5 36 7t30 24L48 21Q39 35 23 30v10z"
        />
        {n % 2 === 0 && (
          <path
            fill={shirt}
            d="M11 23Q12-2 41 4q22 1 24 16l11 4Q51 31 11 23z"
          />
        )}
        <path
          d="M37 36v3m19-3v3m-14 6q5 5 10-1"
          strokeLinecap="round"
          fill="none"
        />
        <path stroke="#d96e59" strokeLinecap="round" d="M28 43h4m25 0h3" />
      </g>
    </svg>
  );
}
export function Plant() {
  return (
    <svg
      viewBox="0 0 80 120"
      stroke="#283c36"
      strokeWidth="2.4"
      strokeLinejoin="round"
    >
      <path
        fill="#537e52"
        d="M39 92Q-4 64 6 40q22-2 33 36Q12 10 37 2q20 23 7 70 3-60 29-51 9 23-29 63Z"
      />
      <path
        fill="#93a757"
        d="M41 88Q3 64 1 79q11 11 40 14 38-7 38-38-25 0-38 33Z"
      />
      <path fill="#b55c40" stroke="#482d2b" d="M14 84h52l-7 32H21Z" />
      <path stroke="#482d2b" fill="#e09265" d="M11 80h58v11H11z" />
    </svg>
  );
}
