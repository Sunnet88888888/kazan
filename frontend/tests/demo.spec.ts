import { test, expect } from "@playwright/test";

test("complete organizer, moderator and resident workflow", async ({
  browser,
}) => {
  test.setTimeout(120000);
  const contexts = await Promise.all([
    browser.newContext(),
    browser.newContext(),
    browser.newContext(),
  ]);
  const [organizer, moderator, resident] = await Promise.all(
    contexts.map((c) => c.newPage()),
  );
  try {
    for (const [page, login] of [
      [organizer, "organizer1"],
      [moderator, "moderator1"],
      [resident, "resident1"],
    ] as const) {
      await page.goto("/login");
      await page.getByLabel("Логин").fill(login);
      await page
        .getByLabel("Пароль")
        .fill(process.env.DEMO_PASSWORD || "city-demo-2026");
      await page.getByRole("button", { name: "Войти", exact: true }).click();
      await expect(page).not.toHaveURL(/login/);
    }
    const title = "Доброе дело браузер " + Date.now();
    await organizer.goto("/organizer/tasks/new");
    await organizer.getByLabel("Название", { exact: true }).fill(title);
    await organizer
      .getByLabel("Польза для города")
      .fill("Помогаем сделать наш город чище и уютнее вместе с жителями");
    await organizer
      .getByLabel("Условия участия")
      .fill("Уберите мусор в парке и подробно расскажите о выполненной работе");
    await organizer.getByRole("button", { name: "Сохранить черновик" }).click();
    await expect(organizer.getByRole("heading", { name: title })).toBeVisible();
    const id = organizer.url().split("/").pop();
    await organizer
      .getByRole("button", { name: "На согласование", exact: true })
      .click();
    await expect(
      organizer.locator(".badge").filter({ hasText: "На согласовании" }),
    ).toBeVisible();
    await moderator.goto("/moderator/tasks/" + id);
    await moderator
      .getByRole("button", { name: "Согласовать", exact: true })
      .click();
    await expect(
      moderator.locator(".badge").filter({ hasText: "Опубликовано" }),
    ).toBeVisible();
    await resident.goto("/app/tasks/" + id);
    await resident
      .getByRole("button", { name: "Участвовать", exact: true })
      .click();
    await resident
      .getByLabel("Расскажите о выполненной работе")
      .fill(
        "Сегодня мы убрали мусор на дорожках парка и собрали несколько мешков. Территория стала чище.",
      );
    await resident.getByRole("button", { name: "Отправить отчёт" }).click();
    await expect(
      resident.locator(".badge").filter({ hasText: "На проверке" }),
    ).toBeVisible();
    const participation = resident.url().split("/").pop();
    await organizer.goto("/organizer/reports/" + participation);
    await organizer
      .getByRole("button", { name: "Принять", exact: true })
      .click();
    await resident.reload();
    await expect(
      resident.locator(".badge").filter({ hasText: "Выполнено" }),
    ).toBeVisible();
    await expect(
      resident.getByText("+25 баллов", { exact: true }),
    ).toBeVisible();
    await resident.goto("/app/rewards");
    await resident
      .getByRole("link")
      .filter({ hasText: "Кофе за доброе дело" })
      .click();
    await resident.getByLabel("Подтверждаю списание 25 баллов").check();
    await resident.getByRole("button", { name: "Получить награду" }).click();
    await expect(
      resident.getByRole("heading", { name: "Город говорит спасибо!" }),
    ).toBeVisible();
    await resident.goto("/app/my-rewards");
    await expect(resident.locator("code").first()).toContainText(
      "DEMO-THANKS-",
    );
    await resident.goto("/app");
    await resident.screenshot({
      path: "test-results/resident-desktop.png",
      fullPage: true,
    });
  } finally {
    await Promise.all(contexts.map((c) => c.close()));
  }
});

test("resident can log in, browse tasks and view wallet on mobile", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/login");
  await page.getByLabel("Логин").fill("resident1");
  await page
    .getByLabel("Пароль")
    .fill(process.env.DEMO_PASSWORD || "city-demo-2026");
  await page.getByRole("button", { name: "Войти", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Маленькие дела. Большие перемены." }),
  ).toBeVisible();
  await page.getByRole("link", { name: "Найти доброе дело" }).click();
  await expect(
    page.getByRole("heading", { name: "Найдите своё доброе дело" }),
  ).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  await page.goto("/app/wallet");
  await expect(
    page.getByRole("heading", { name: "Баланс и история" }),
  ).toBeVisible();
  await page.screenshot({
    path: "test-results/resident-mobile.png",
    fullPage: true,
  });
});

test("organizer sees task creation and moderator sees review queue", async ({
  page,
}) => {
  for (const role of ["organizer", "moderator"]) {
    await page.goto("/login");
    await page.getByLabel("Логин").fill(role + "1");
    await page
      .getByLabel("Пароль")
      .fill(process.env.DEMO_PASSWORD || "city-demo-2026");
    await page.getByRole("button", { name: "Войти", exact: true }).click();
    await expect(page).toHaveURL(new RegExp("/" + role + "$"));
    await page.goto("/" + role + "/tasks");
    await expect(
      page.getByRole("heading", { name: "Задания города" }),
    ).toBeVisible();
  }
});
