import { chromium } from "@playwright/test";
const browser = await chromium.launch({ channel: "chrome", headless: true });
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
page.on("pageerror", (e) => console.log(e.message.slice(0, 200)));
page.on("response", (r) => {
  if (r.status() >= 400)
    console.log(r.status(), r.url().split("/").pop().slice(0, 25));
});
page.setDefaultTimeout(15000);
await page.goto(process.env.DEMO_URL || "http://127.0.0.1:15173/");
const snap = async (name) => {
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: "../docs/screenshots/" + name + ".png" });
};
const btn = (s) => page.getByRole("button", { name: s, exact: true }).click();
await page.locator(".slot").first().waitFor();
const buy = async () => {
  await btn("Закупка");
  await btn("На день");
  await page.locator(".supply>.primary").click();
  await page.locator(".settings").waitFor();
};
const resize = async (width, height) => {
  await page.setViewportSize({ width, height });
  await page.waitForTimeout(300);
};
await page.getByLabel("Цена на полке").fill("58");
await page.getByText("Автозакупка", { exact: true }).click();
await btn("Применить изменения");
await page.locator(".auto").waitFor();
for (let n = 1; n <= 6; n++) {
  await buy();
  if (n === 1) {
    await page.waitForTimeout(5400);
    await snap("desktop-1440x900");
    await resize(1024, 768);
    await snap("tablet-1024x768");
    await resize(390, 844);
    await snap("mobile-390x844");
    await resize(1440, 900);
  }
  await btn("+1 день");
  await page
    .getByTestId("day")
    .filter({ hasText: new RegExp("^" + (n + 1) + "$") })
    .waitFor();
  if (n === 2) {
    await page.waitForTimeout(1450);
    await snap("customers");
  }
}
const dialog = page.getByRole("dialog"),
  tab = async (s) => {
    await dialog.getByRole("button", { name: s, exact: true }).click();
    await page.waitForTimeout(440);
  };
await btn("Сводка");
await page.waitForTimeout(600);
await snap("summary");
await tab("Аналитика");
await page.getByText("Индекс спроса", { exact: true }).waitFor();
await page.waitForTimeout(800);
await snap("analytics");
await tab("Операции");
await page.getByLabel("Тип операции").selectOption("SALE");
await page
  .locator("tbody")
  .getByText(/Продажа/)
  .first()
  .waitFor();
await dialog.getByRole("button", { name: "Связи операции" }).first().click();
await page.locator(".links").waitFor();
await page.waitForTimeout(300);
await snap("journal");
await tab("Развитие");
await page
  .locator("dialog")
  .getByText("Все условия выполнены")
  .first()
  .waitFor();
await snap("network");
await page.getByRole("button", { name: /Расширить за/ }).click();
await page.locator('[data-pid="12"]').waitFor();
await buy();
await page.waitForTimeout(5400);
await snap("big");

await browser.close();
