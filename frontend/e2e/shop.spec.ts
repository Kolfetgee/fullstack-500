import { test, expect } from "@playwright/test";
for (const [width, height] of [
  [1440, 900],
  [1024, 768],
  [390, 844],
]) {
  test("Ларёк, поставка и сохранение " + width, async ({ page }) => {
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    const button = (name: string) =>
      page.getByRole("button", { name, exact: true });
    const day = page.getByTestId("day");
    await page.setViewportSize({ width, height });
    await page.goto("/");
    await expect(page.locator(".slot")).toHaveCount(6);
    await expect(day).toHaveText("1");
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(width);
    expect(
      await page
        .locator(".slot")
        .evaluateAll((slots) =>
          slots.every((el) => el.clientHeight >= 44 && el.clientWidth >= 44),
        ),
    ).toBe(true);
    await page.locator('[data-pid="1"]').click();
    await button("Первая закупка").click();
    await button("На день").click();
    await page.locator(".supply>.primary").click();
    await expect(page.locator(".empty")).toHaveCount(0);
    await page.locator('[data-pid="1"]').click();
    await page.getByLabel("Цена на полке").fill("59,50");
    await page.getByText("Автозакупка", { exact: true }).click();
    await button("Применить изменения").click();
    await expect(page.locator(".slot .auto")).toHaveCount(1);
    await button("+1 день").click();
    await expect(day).toHaveText("2");
    await expect(page.locator(".actor").first()).toHaveCSS("--x", /px/);
    await expect(page.locator(".proceeds")).toBeAttached();
    const cash = await page.getByTestId("cash").innerText();
    await page.reload();
    await expect(page.getByTestId("cash")).toHaveText(cash);
    await expect(day).toHaveText("2");
    await expect(page.locator('[data-pid="1"]')).toContainText("59,50");
    await button("7 дней").click();
    await expect(day).toHaveText("9", { timeout: 15000 });
    await page.locator('[data-pid="2"]').click();
    await button("События").click();
    await expect(page.locator("aside .note").first()).toBeVisible();
    if (width < 768) {
      await expect(page.locator("aside")).toHaveCSS("position", "fixed");
      expect(
        await page
          .locator(".shelves")
          .evaluate(
            (e) => getComputedStyle(e).gridTemplateColumns.split(" ").length,
          ),
      ).toBe(2);
      await button("Свернуть").click();
    }
    await button(width < 768 ? "Отчёты" : "Сводка").click();
    const dialog = page.getByRole("dialog");
    await dialog.getByRole("button", { name: "Склад", exact: true }).click();
    await dialog.getByLabel("Способ пополнения").selectOption("yes");
    await dialog.getByLabel("Вид товара").selectOption("BEVERAGES");
    await expect(dialog.locator("tbody tr")).toHaveCount(1);
    await dialog.getByRole("button", { name: "Операции", exact: true }).click();
    await dialog.getByText("Фильтры по дням, точкам и товарам").click();
    await dialog.getByLabel("С дня").fill("2");
    await dialog.getByLabel("По день").fill("8");
    await dialog
      .getByLabel("Точка", { exact: true })
      .selectOption({ index: 1 });
    await dialog.getByLabel("Тип операции").selectOption("SALE");
    await dialog.getByPlaceholder("Товар, покупатель, операция").fill("вода");
    await expect(dialog.locator("tbody tr").first()).toContainText("Продажа");
    if (width < 768)
      await expect(dialog.locator("tbody tr").first()).toHaveCSS(
        "display",
        "grid",
      );
    await dialog
      .getByRole("button", { name: "Связи операции" })
      .first()
      .click();
    await expect(dialog.locator(".links")).toContainText("Питьевая вода");
    await expect(dialog).toContainText("MATCH");
    expect(
      await dialog.evaluate((el) => el.scrollWidth <= el.clientWidth),
    ).toBe(true);
    expect(errors).toEqual([]);
  });
}
