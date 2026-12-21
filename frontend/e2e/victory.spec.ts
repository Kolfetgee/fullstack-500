import { test, expect } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { resolve } from "node:path";

// Opt in only with the server's isolated QA database in the test environment.
test("Последний день сети, победа и повторный вход", async ({ page }) => {
  test.skip(
    !process.env.FS500_QA_PYTHON,
    "Требуется тестовое окружение Python с доступом к той же отдельной PostgreSQL.",
  );
  test.setTimeout(150000);
  const setup = `
from tests.e2e_sim.balance_bot import Bot
b=Bot(20260201)
for day in range(1,32):
    b.operator()
    b.run("advance-day")
    b.verify(day,day)
b.operator()
assert b.days[-1]["status"] == "ACTIVE"
print(b.player)
`;
  const profile = execFileSync(process.env.FS500_QA_PYTHON!, ["-c", setup], {
    cwd: resolve("../backend"),
    encoding: "utf8",
  }).trim();
  await page.addInitScript(
    (key) => localStorage.setItem("fs500.player", key),
    profile,
  );
  await page.goto("/");
  const store = page.getByLabel("Торговая точка");
  await expect(store.locator("option")).toHaveCount(3);
  await store.selectOption({ index: 2 });
  await expect(page.locator(".slot")).toHaveCount(12);
  await expect(page.getByTestId("day")).toHaveText("32");
  const button = page.getByRole("button", { name: "+1 день" });
  await button.click();
  await expect(page.locator(".wrap")).toContainText("Победа!");
  await expect(button).toBeDisabled();
  await page.reload();
  await expect(page.locator(".wrap")).toContainText("Победа!");
  await page.locator("nav").getByText("Операции").click();
  await expect(page.getByRole("dialog")).toContainText("MATCH");
});
