import { test, expect, type Page } from "@playwright/test";
const button = (p: Page, n: string) =>
  p.getByRole("button", { name: n, exact: true });
async function buy(p: Page) {
  await button(p, "Закупка").click();
  await button(p, "На день").click();
  await p.locator(".supply>.primary").click();
  await expect(p.locator(".settings")).toBeAttached();
}
async function trade(p: Page, n: number) {
  await buy(p);
  await button(p, "+1 день").click();
  await expect(p.getByTestId("day")).toHaveText(String(n + 1));
}
for (const [width, height] of [
  [1440, 900],
  [1024, 768],
  [390, 844],
]) {
  test("Управление и расчёты " + width, async ({ page: p }) => {
    const errors: string[] = [];
    p.on("pageerror", (e) => errors.push(e.message));
    await p.setViewportSize({ width, height });
    await p.goto("/");
    const dialog = p.getByRole("dialog"),
      tab = (n: string) =>
        dialog.getByRole("button", { name: n, exact: true }).click();
    await trade(p, 1);
    await button(p, width < 768 ? "Отчёты" : "Сводка").click();
    await expect(dialog).toContainText("Чистая прибыль");
    await tab("Склад");
    await expect(dialog.locator("tbody tr")).toHaveCount(6);
    await tab("Операции");
    await expect(dialog).toContainText("MATCH");
    await dialog.getByLabel("Тип операции").selectOption("SALE");
    await dialog.getByPlaceholder("Товар, покупатель, операция").fill("вода");
    await expect(dialog.locator("tbody tr").first()).toContainText("Продажа");
    await dialog
      .getByRole("button", { name: "Связи операции" })
      .first()
      .click();
    await expect(dialog.locator(".links")).toContainText("Питьевая вода");
    await expect(dialog.locator(".links")).toContainText("Касса");
    await tab("Аналитика");
    await expect(dialog).toContainText("Индекс спроса", { timeout: 15000 });
    await dialog.getByLabel("График").selectOption("2");
    await expect(dialog).toContainText("Доля упущенных");
    await tab("Кошелёк");
    const v = dialog.getByLabel("Сумма перевода");
    await v.fill("999999");
    await expect(button(p, "Перевести в кошелёк")).toBeDisabled();
    await v.fill("100,01");
    await tab("Перевести в кошелёк");
    await expect(p.locator("header")).toContainText("100,01");
    await button(p, "Открыть кошелёк").click();
    await expect(dialog).toContainText("День 2 · Перевод");
    await tab("Аналитика");
    await dialog.getByText("Сброс адаптации", { exact: true }).click();
    p.once("dialog", (d) => d.accept());
    await tab("Подтвердить сброс");
    await expect(dialog).not.toBeVisible();
    await p.reload();
    await expect(p.locator("header")).toContainText("100,01");
    await expect(p.getByTestId("day")).toHaveText("2");
    expect(await p.evaluate(() => document.documentElement.scrollWidth)).toBe(
      width,
    );
    expect(errors).toEqual([]);
  });
}
test("Расширение, полки и отчёты", async ({ page: p }) => {
  await p.goto("/");
  for (let day = 1; day <= 6; day++) await trade(p, day);
  await button(p, "Развитие").click();
  await p.getByRole("button", { name: /Расширить за/ }).click();
  await expect(p.locator(".slot")).toHaveCount(12);
  await buy(p);
  await p.reload();
  await expect(p.locator(".slot")).toHaveCount(12);
  await button(p, "+1 день").click();
  await expect(p.getByTestId("day")).toHaveText("8");
  await button(p, "Операции").click();
  await expect(p.getByRole("dialog")).toContainText("MATCH");
});
test("Игры, резерв и банкротство", async ({ page: p }) => {
  await p.goto("/");
  await p.locator("nav").getByText("Мои игры").click();
  await p.getByPlaceholder("Название новой игры").fill("Новая точка");
  await button(p, "Новая игра").click();
  await expect(p.locator("header")).toContainText("Новая точка");
  await button(p, "Открыть кошелёк").click();
  await p.getByLabel("Резерв, ₽").fill("1000");
  await button(p, "Сохранить резерв").click();
  await expect(p.getByRole("dialog")).toContainText("149 000");
  await p.getByLabel("Сумма перевода").fill("149000");
  await button(p, "Перевести в кошелёк").click();
  await expect(p.getByRole("dialog")).not.toBeVisible();
  p.once("dialog", (d) => d.accept());
  await button(p, "7 дней").click();
  await expect(p.locator(".wrap")).toContainText("Банкротство");
  await expect(button(p, "+1 день")).toBeDisabled();
  await p.reload();
  await expect(p.locator(".wrap")).toContainText("Банкротство");
  await p.locator("nav").getByText("Мои игры").click();
  await p
    .getByRole("dialog")
    .getByText(/Своя лавка · День/)
    .click();
  await expect(button(p, "+1 день")).toBeEnabled();
});

test("Архив только для чтения и доступ к новой игре", async ({ page: p }) => {
  await p.goto("/");
  await p.locator("nav").getByText("Мои игры").click();
  const dlg = p.getByRole("dialog");
  await dlg.getByLabel("Название игры").fill("Старая лавка");
  await button(p, "Переименовать").click();
  await expect(dlg).toContainText("Старая лавка");
  p.once("dialog", (d) => d.accept());
  await button(p, "В архив").click();
  await expect(p.locator(".wrap")).toContainText("В архиве");
  await expect(p.getByLabel("Цена на полке")).toBeDisabled();
  await p.locator("nav").getByText("Мои игры").click();
  await p.getByPlaceholder("Название новой игры").fill("Продолжение");
  await button(p, "Новая игра").click();
  await expect(p.locator("header")).toContainText("Продолжение");
  await expect(button(p, "+1 день")).toBeEnabled();
});
