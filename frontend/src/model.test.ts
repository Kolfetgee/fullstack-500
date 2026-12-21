import { it, expect, describe } from "vitest";
import { amount, basket, cents, rub, sum, fill, type SKU } from "./model";
describe("Деньги и склад", () => {
  it("складывает без двоичной погрешности", () =>
    expect(sum("0.10", "0.20")).toBe(30n));
  it("принимает запятую и пополняет копейки", () =>
    expect(amount(cents("9,7"))).toBe("9.70"));
  it("сохраняет знак нулевых рублей", () =>
    expect(rub("-0.09")).toBe("-0,09 ₽"));
  it("работает с большими суммами", () =>
    expect(amount(cents("123456789012345.67"))).toBe("123456789012345.67"));
  it("применяет готовую цену сервера и не включает нулевые строки", () =>
    expect(
      basket(
        [
          { product_id: 1, purchase_price: "1.03" },
          { product_id: 2, purchase_price: "2.15" },
        ] as SKU[],
        { 1: 3, 2: 0 },
      ),
    ).toEqual({
      items: [{ product_id: 1, quantity: 3 }],
      units: 3,
      cost: 309n,
    }));
  it("ограничивает заполнение полки при нулевой партии", () =>
    expect(fill({ quantity: 1, reorder_quantity: 0 } as SKU)).toBe(1));
  it("отличает низкие остатки", () =>
    expect(fill({ quantity: 3, reorder_quantity: 10 } as SKU)).toBe(0.3));
});
