import { test, expect } from "@playwright/test";

test("coordinator invites a member who joins and signs back in", async ({
  page,
  browser,
}) => {
  await page.goto("/");
  await page.getByLabel("Workspace name").fill("15th Floor");
  await page.getByLabel("Your name").fill("Drew");
  await page.getByLabel("Email").fill("drew@example.com");
  await page
    .getByLabel("Password", { exact: true })
    .fill("correct horse battery staple");
  await page
    .getByLabel("Setup key")
    .fill("browser-test-setup-key-with-32-characters");
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(
    page.getByRole("heading", { name: "Team overview" }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Invite member", exact: true })
    .first()
    .click();
  await page.getByLabel("Email address").fill("alice@example.com");
  await page.getByRole("button", { name: "Create invitation" }).click();
  const invite = await page.getByLabel("Invitation link").inputValue();
  const context = await browser.newContext();
  const member = await context.newPage();
  await member.goto(invite);
  await member.getByLabel("Your name").fill("Alice");
  await member
    .getByLabel("Password", { exact: true })
    .fill("secure member passphrase");
  await member.route("**/api/workspace", (route) => route.abort(), {
    times: 1,
  });
  await member.getByRole("button", { name: "Join workspace" }).click();
  await member.getByRole("button", { name: "Retry connection" }).click();
  await expect(
    member.getByRole("heading", { name: "Team overview" }),
  ).toBeVisible();
  await expect(
    member.getByText("Alice", { exact: true }).first(),
  ).toBeVisible();
  await expect(
    member.getByRole("button", { name: "Invite member", exact: true }),
  ).toHaveCount(0);
  await member.reload();
  await expect(
    member.getByText("Alice", { exact: true }).first(),
  ).toBeVisible();
  await member.getByRole("button", { name: "Sign out" }).click();
  await member.getByLabel("Email").fill("alice@example.com");
  await member
    .getByLabel("Password", { exact: true })
    .fill("secure member passphrase");
  await member.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(
    member.getByRole("heading", { name: "Team overview" }),
  ).toBeVisible();
  await page.reload();
  await expect(page.getByText("Alice", { exact: true }).first()).toBeVisible();
  await page.screenshot({
    path: test.info().outputPath("overview-dark.png"),
    fullPage: true,
  });
  await page.getByRole("button", { name: "Switch to light theme" }).click();
  await expect(page.locator("html")).not.toHaveClass(/dark/);
  await page.screenshot({
    path: test.info().outputPath("overview-light.png"),
    fullPage: true,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({
    path: test.info().outputPath("overview-mobile.png"),
    fullPage: true,
  });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  await context.close();
});
