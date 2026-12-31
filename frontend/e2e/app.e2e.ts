/** The real app and server in real browsers, with only the keyboard (QR6, QR17). */
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { expect, type Locator, type Page, type Route, test } from "@playwright/test";
import type { AxeResults } from "axe-core";
import { toLink } from "../src/link";

const AXE = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");
const THEMES = ["light", "dark", "hc-light", "hc-dark"];
/** Beyond the forecast, so that the server asks no weather service. */
const DAY = new Date(Date.now() + 30 * 864e5).toISOString().slice(0, 10);
const PIXEL =
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==";

/** Fixed answers in place of swisstopo. Gives back whatever else the page asked for or got wrong. */
async function prepare(page: Page): Promise<string[]> {
  const wrong: string[] = [];
  page.on("pageerror", (error) => wrong.push(error.message));
  await page.route(/^https?:\/\/(?!localhost[:/])/, (route) => {
    const url = new URL(route.request().url());
    const headers = { "Access-Control-Allow-Origin": "*" };
    const json = (answer: unknown) => route.fulfill({ headers, json: answer });
    if (url.pathname.endsWith("/style.json")) return json({ version: 8, sources: {}, layers: [] });
    if (url.pathname.endsWith("/SearchServer")) {
      const attrs = { origin: "address", label: "Bahnhofplatz 1 <b>8001 Zürich</b>" };
      return json({ results: [{ attrs: { ...attrs, lon: 8.5402, lat: 47.3782 } }] });
    }
    if (url.pathname.endsWith("/profile.json"))
      return json([0, 1, 2, 3].map((i) => ({ dist: i * 40_000, alts: { COMB: 400 + i * 100 } })));
    if (url.host === "wms.geo.admin.ch")
      return route.fulfill({
        headers,
        contentType: "image/png",
        body: Buffer.from(PIXEL, "base64"),
      });
    wrong.push(`asked ${url.host}`);
    return route.abort();
  });
  return wrong;
}

/** With the keyboard. The focus has to be on something afterwards, or the rider starts over. */
async function press(page: Page, button: Locator, next: Locator) {
  await expect(button).toHaveJSProperty("tabIndex", 0);
  await button.focus();
  await page.keyboard.press("Enter");
  await expect(next).toBeFocused();
}

/** And that nothing moves by itself in the meantime. */
async function checkAccessibility(page: Page, screen: string) {
  const before = await shifted(page);
  await page.evaluate(AXE);
  for (const theme of THEMES) {
    const problems = await page.evaluate(async (theme) => {
      document.documentElement.dataset.theme = theme;
      document.documentElement.style.colorScheme = theme.replace("hc-", "");
      // Half faded text has too little contrast.
      await Promise.all(document.getAnimations().map((one) => one.finished.catch(() => {})));
      const { axe } = window as unknown as { axe: { run: () => Promise<AxeResults> } };
      const { violations } = await axe.run();
      return violations.map(({ id, nodes }) => `${id}: ${nodes.map((node) => node.html).join()}`);
    }, theme);
    expect.soft(problems, `${screen}, ${theme}`).toEqual([]);
  }
  const moved = await page.evaluate(() => (window as unknown as { moved: string }).moved);
  expect.soft(await shifted(page), `something moves on ${screen}, last: ${moved}`).toBe(before);
  const isWider = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth);
  expect.soft(isWider, `${screen} is wider than the window`).toBe(false);
}

/** How much the browser says has moved by itself so far. Only Chromium measures that. */
const shifted = (page: Page) =>
  page.evaluate(() => (window as unknown as { shifted: number }).shifted);

function watchShifts(page: Page) {
  return page.addInitScript(() => {
    const all = window as unknown as { shifted: number; moved: string };
    [all.shifted, all.moved] = [0, "nothing"];
    new PerformanceObserver((list) => {
      for (const one of list.getEntries() as unknown as Shift[])
        if (!one.hadRecentInput) {
          all.shifted += one.value; // Otherwise the rider did it.
          all.moved = one.sources
            .map(({ node, previousRect: from, currentRect: to }) => {
              const text = node?.textContent?.trim().slice(0, 40);
              return `${node?.nodeName} "${text}" from ${from.y} to ${to.y}`;
            })
            .join(", ");
        }
    }).observe({ type: "layout-shift" });
    interface Shift extends PerformanceEntry {
      hadRecentInput: boolean;
      sources: { node: Node | null; previousRect: DOMRect; currentRect: DOMRect }[];
      value: number;
    }
  });
}

test("qr6 fr24 the chosen ride has the accent of the theme everywhere", async ({ page }) => {
  const wrong = await prepare(page);
  // "Weather in numbers" needs a forecast.
  await page.route(/api\/(suggestions|generated)$/, async (route) => {
    const response = await route.fetch();
    // The first rides come early, on a line of their own.
    const lines = (await response.text()).trim().split("\n");
    const wet = lines.map((line) => {
      const found = JSON.parse(line) as { loops: { forecast: { parts: object[] } }[] };
      for (const { forecast } of found.loops) Object.assign(forecast.parts[0]!, { rain: 1 });
      return JSON.stringify(found);
    });
    await route.fulfill({ response, body: wet.join("\n") });
  });
  await search(page, true);
  await page.click("#show-unknown");
  await expect(page.locator(".holder").first()).toBeVisible();
  await expect(page.locator(".holder")).toHaveCount(0);
  const chosen = page.locator(".choice[aria-current=true]");
  /** What a token of the theme is as a colour. */
  const ACCENT = "--accent";
  const inAllThemes = async (part: Locator, property: string, token = ACCENT) => {
    for (const theme of THEMES) {
      await page.evaluate((theme) => (document.documentElement.dataset.theme = theme), theme);
      const colour = await page.evaluate((token) => {
        const probe = document.body.appendChild(document.createElement("i"));
        probe.style.color = `var(${token})`;
        const { color } = getComputedStyle(probe);
        probe.remove();
        return color;
      }, token);
      expect(colour, theme).toMatch(/^rgb\(/);
      await expect
        .poll(
          () =>
            part.evaluate((one, name) => getComputedStyle(one).getPropertyValue(name), property),
          { message: `${theme}, ${property}` },
        )
        .toContain(colour);
    }
  };
  if (page.viewportSize()!.width < 640) {
    const lines = chosen.locator("polyline:not(.other)");
    await inAllThemes(lines.first(), "stroke", "--canvas");
    await inAllThemes(lines.last(), "stroke");
    await page.click("#show-map");
  } else await inAllThemes(chosen, "background-image");
  await inAllThemes(page.locator(".plot polyline"), "stroke");
  await page.getByRole("button", { name: "Weather in numbers" }).click();
  await page.locator("tbody tr").first().click();
  await inAllThemes(page.locator("tr.active th"), "box-shadow");
  expect(wrong).toEqual([]);
});

test("qr17 a ride from the search to a shared link", async ({ page, context }) => {
  const wrong = await prepare(page);
  await watchShifts(page);
  const title = (id: string) => page.locator(`#${id}-title`);
  const named = (name: string | RegExp) => page.getByRole("button", { name });

  await page.goto("/");
  await checkAccessibility(page, "welcome");
  await press(page, named("Plan a ride"), page.locator("#start"));

  await page.keyboard.type("Bahnhofplatz 1 Zürich");
  await expect(page.locator("#start-0")).toBeVisible();
  await page.keyboard.press("Enter");
  await expect(page.locator("#start")).toHaveValue(/Bahnhofplatz/);
  await page.fill("#date", DAY);
  await page.fill("#leave", "09:00");
  await page.fill("#back", "17:00");
  await checkAccessibility(page, "form");

  await press(page, page.locator("#find"), title("loops"));
  const anyway = page.locator("#show-unknown");
  await expect(title("loops")).not.toHaveText(/Looking/);
  if (await anyway.count()) await press(page, anyway, title("loops"));
  // New cards in place of the placeholders are no shift for the browser, so the list is checked too.
  const list = page.locator("section[aria-labelledby=loops-title] > ul");
  const top = async () => (await list.boundingBox())?.y;
  await expect(page.locator(".holder").first()).toBeVisible();
  await expect(title("loops")).toBeInViewport(); // The button was below the list.
  const [before, shiftedBefore] = [await top(), await shifted(page)];
  await expect(page.locator(".holder")).toHaveCount(0);
  expect(await top(), "the list moves when the rides arrive").toBe(before);
  expect(await shifted(page), "something moves when the rides arrive").toBe(shiftedBefore);
  await expect(title("loops")).toBeFocused();
  await checkAccessibility(page, "list");

  await press(page, page.locator("[id^=open-]").first(), title("loop"));
  const opened = await shifted(page);
  await page.waitForTimeout(1000); // Heights and other details arrive late.
  expect(await shifted(page), "something moves on the ride").toBe(opened);
  await checkAccessibility(page, "ride");

  if (page.viewportSize()!.width < 640) {
    const showMap = page.locator("#show-map");
    await press(page, showMap, page.locator("#close-map"));
    await checkAccessibility(page, "map");
    await press(page, page.locator("#close-map"), showMap);
  }

  const closed = await shifted(page);
  await press(page, page.locator("#share"), title("sharing"));
  const copy = named("Copy link");
  await expect(page.locator(".progress")).toHaveText(/^(Others see|Choose where)/);
  expect(await shifted(page), "something moves while the panel loads").toBe(closed);
  await checkAccessibility(page, "sharing");
  await press(page, named(/^Close$/), page.locator("#share"));
  await press(page, page.locator("#share"), title("sharing"));
  const nearest = page.getByRole("radio", { name: / km$/ }).first();
  await nearest.focus();
  await page.keyboard.press("Space");
  await expect(copy).toBeEnabled();
  // The ride is beyond the forecast, so there is always something to confirm (QR19).
  await press(page, copy, title("share"));
  await checkAccessibility(page, "warnings");
  await press(page, named("I understand, share it"), copy);
  const link = await page.getByLabel("Link", { exact: true }).inputValue();

  const other = await context.newPage();
  await watchShifts(other);
  const alsoWrong = await prepare(other);
  await other.goto(link);
  await expect(other.locator("#shared-title")).toBeFocused();
  await expect(other.getByRole("button", { name: "Save as GPX" })).toBeVisible();
  await checkAccessibility(other, "shared ride");
  expect(await shifted(other), "something moves when the shared ride arrives").toBe(0);
  expect([...wrong, ...alsoWrong]).toEqual([]);
});

test("fr58 stamps with the keyboard, and their link on another device", async ({
  page,
  browser,
}) => {
  const wrong = await prepare(page);
  await watchShifts(page);
  await page.goto("/");
  const passport = page.getByRole("button", { name: "Your passport" });
  await press(page, passport, page.locator("#passport-title"));
  await checkAccessibility(page, "passes to ride");

  const furka = page.getByRole("button", { name: "Furka" });
  await page.getByRole("searchbox", { name: "Find a pass" }).fill("furka");
  await furka.focus();
  const top = () => furka.evaluate((one) => (one.parentElement as HTMLElement).offsetTop);
  const place = await top();
  const map = page.getByRole("img", { name: /Map of Switzerland/ });
  await expect(map.locator(".ridden")).toHaveCount(0);
  await page.keyboard.press("Space");
  await expect(map.locator(".ridden")).toHaveCount(1);
  await expect(furka).toHaveAttribute("aria-pressed", "true");
  await expect(furka).toBeFocused();
  expect(await top()).toBe(place);

  await page.getByRole("radio", { name: "To ride" }).focus();
  await page.keyboard.press("ArrowRight");
  await expect(furka).toBeVisible();
  await checkAccessibility(page, "ridden passes");

  const copy = page.getByRole("button", { name: "Copy my passport link" });
  await copy.focus();
  await page.keyboard.press("Enter");
  const link = await page.getByLabel("Your passport link").inputValue();
  await press(page, page.getByRole("button", { name: "Back" }), passport);

  const device = await browser.newContext();
  const other = await device.newPage();
  const alsoWrong = await prepare(other);
  await other.goto(link);
  await expect(other.locator("#passport-title")).toBeVisible();
  await expect(other.getByText(/^1 of \d+ ridden/)).toBeVisible();
  expect(new URL(other.url()).hash).toBe("");
  await device.close();
  expect([...wrong, ...alsoWrong]).toEqual([]);
});

test("qr6 fr52 the colours and the view are in the settings, and are kept", async ({ page }) => {
  const wrong = await prepare(page);
  await watchShifts(page);
  await page.goto("/");
  const settings = page.getByRole("button", { name: "Settings" });
  const simple = page.getByRole("radio", { name: "Simple" });
  const all = page.getByRole("radio", { name: "All" });
  const colours = page.getByLabel("Theme");
  const open = async () => {
    await settings.focus();
    await page.keyboard.press("Enter");
    await expect(simple).toBeVisible();
  };
  await open();
  await checkAccessibility(page, "settings");
  await simple.focus();
  await page.keyboard.press("ArrowRight");
  await expect(all).toBeChecked();
  await expect(all).toBeFocused();
  await colours.selectOption("dark");

  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await open();
  await expect(all).toBeChecked();
  await expect(colours).toHaveValue("dark");

  await page.evaluate(() => localStorage.setItem("dryline-passport", '["furka"]'));
  await page.reload();
  await open();
  await page.getByRole("button", { name: "Delete everything" }).press("Enter");
  await page.getByRole("button", { name: "Yes, delete it all" }).press("Enter");
  await expect(simple).toBeHidden();
  await open();
  await expect(simple).toBeChecked();
  await expect(colours).toHaveValue("auto");
  expect(wrong).toEqual([]);
});

async function search(page: Page, showsAll = false, button = "#find") {
  await page.goto("/");
  await page.getByRole("button", { name: "Plan a ride" }).click();
  if (showsAll) {
    await page.getByRole("button", { name: "Settings" }).click();
    await page.getByRole("radio", { name: "All" }).check();
    await page.keyboard.press("Escape");
  }
  await page.fill("#start", "Bahnhofplatz 1 Zürich");
  await page.locator("#start-0").click();
  await page.fill("#date", DAY);
  await page.fill("#leave", "09:00");
  await page.fill("#back", "17:00");
  await page.click(button);
}

test("fr8 qr6 what the signs of fuel stations and rest stops say, with only the keyboard", async ({
  page,
}) => {
  const wrong = await prepare(page);
  await watchShifts(page);
  // Made up, because the map package of the test can be without them
  const places = Array.from({ length: 40 }, (_, i) => ({
    ...{ kind: i % 2 ? "picnic_site" : "fuel", name: `Stop ${i}`, metres: i * 1000 },
    ...{ lon: 8.6 + i / 200, lat: 47.3, opening_hours: null, is_open: null },
  }));
  await page.route(/api\/(suggestions|generated)$/, async (route) => {
    const response = await route.fetch();
    const lines = (await response.text()).trim().split("\n");
    const filled = lines.map((line) => {
      const found = JSON.parse(line) as { loops: object[] };
      for (const loop of found.loops) Object.assign(loop, { places });
      return JSON.stringify(found);
    });
    await route.fulfill({ response, body: filled.join("\n") });
  });
  await search(page, true);
  await page.click("#show-unknown");
  await expect(page.locator(".holder").first()).toBeVisible();
  await expect(page.locator(".holder")).toHaveCount(0);
  await press(page, page.locator("[id^=open-]").first(), page.locator("#loop-title"));
  await expect(page.locator(".ride")).not.toContainText("Stop 1"); // Only on the map (#293)
  if (page.viewportSize()!.width < 640)
    await press(page, page.locator("#show-map"), page.locator("#close-map"));
  const list = page.getByRole("region", { name: "Fuel stations and rest stops" });
  const isFocused = () => list.evaluate((one) => one === document.activeElement);
  const stops = page.getByRole("button", { name: /stops \(40\)$/ });
  await expect(list).toHaveCount(0);
  await press(page, stops, stops);
  // Back past the other switches
  for (let i = 0; i < 6 && !(await isFocused()); i++) await page.keyboard.press("Shift+Tab");
  await expect(list).toBeFocused();
  await expect(list.getByRole("listitem").nth(1)).toHaveText("Stop 1. Picnic site. After 1 km");
  const box = (await list.boundingBox())!;
  const map = (await page.locator(".map > .canvas").boundingBox())!;
  expect(box.height).toBeGreaterThan(100);
  expect(box.y).toBeGreaterThan(map.y);
  expect(box.y + box.height).toBeLessThan(map.y + map.height);
  if (page.viewportSize()!.width > 640) expect(box.x).toBeGreaterThan(map.x + 24); // The handle
  await page.keyboard.press("End");
  await expect(list.getByRole("listitem").last()).toBeInViewport();
  await checkAccessibility(page, "list of stops on the map");
  await page.keyboard.press("Tab");
  expect((await list.boundingBox())!.height).toBeLessThan(2);
  await checkAccessibility(page, "signs of stops on the map");
  await press(page, stops, stops);
  await expect(list).toHaveCount(0);
  expect(wrong).toEqual([]);
});

test("fr47 c3 the sources and limits open beside the search", async ({ page, context }) => {
  const wrong = await prepare(page);
  await search(page);
  const title = page.locator("#loops-title");
  await expect(title).not.toHaveText(/Looking/);
  await expect(page.getByText(/^Dryline is a planning aid/)).toBeVisible();
  const opened = context.waitForEvent("page");
  await page.getByRole("link", { name: /^Sources and limits/ }).focus();
  await page.keyboard.press("Enter");
  const sources = await opened;
  await sources.waitForLoadState();
  await expect(sources.getByRole("heading", { level: 1 })).toHaveText("Sources and limits");
  await expect(sources.getByRole("img", { name: /How data reaches you/ })).toBeVisible();
  const theme = sources.getByRole("combobox", { name: "Theme" });
  await expect(theme).toBeVisible();
  await theme.selectOption("dark");
  await expect(sources.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await sources.reload();
  await expect(sources.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(sources.getByRole("combobox", { name: "Theme" })).toHaveValue("dark");
  await sources.getByRole("combobox", { name: "Theme" }).selectOption("auto");
  await checkAccessibility(sources, "sources");
  await expect(title).toBeVisible();
  expect(wrong).toEqual([]);
});

test("fr30 the days of a saved ride arrive without moving it", async ({ page }) => {
  const wrong = await prepare(page);
  await watchShifts(page);
  await page.clock.setFixedTime(NOW);
  let answer = () => {};
  const isAsked = new Promise<void>((resolve) => (answer = resolve));
  let count = 0;
  await page.route("**/api/{rides,days}", async (route) => {
    if (route.request().url().endsWith("/rides"))
      return route.fulfill({ json: answerWith(rideWith("own", at("13:00"), at("16:00"))) });
    count++;
    await isAsked;
    const { days } = route.request().postDataJSON() as { days: string[] };
    const json = days.map((date, i) => ({
      ...{
        date,
        departure: `${date}T09:00:00Z`,
        outlook: i === 1 ? "over" : "dry",
        over: ["rain"],
      },
      ...{ is_sunny: true, is_closed: false, checked: NOW, rank: [0, 0, 0, 0] },
      warnings: i === 2 ? ["ice"] : [],
    }));
    await route.fulfill({ json });
  });
  const ride = {
    ...{ start: { name: "Zürich main station", position: [8.5402, 47.3782] }, end: null },
    ...{ date: "2027-07-03", leave: "10:00", back: "17:00", maxRidingMinutes: 360 },
    ...{ breakMinutes: null, fuel: null, limits: { rain: 0, temperature: 5, gusts: 60 } },
    roads: { curviness: "most", motorways: false, tolls: true, unpaved: false },
  };
  const own = {
    ...{ name: "Klausen", publicName: "Klausen", end: null, privatePlaces: [], notes: [] },
    waypoints: [{ name: "Klausen", position: [8.85, 46.87], isPublic: true }],
  };
  const saved = {
    ...{ id: "one", name: "Klausen", isFavourite: true, loaded: at("08:40"), hash: null },
    found: answerWith(rideWith("own", at("08:00"), at("11:00"))),
    plan: { own, ride },
  };
  await page.addInitScript(
    (saved) => localStorage.setItem("dryline-rides", JSON.stringify([saved])),
    saved,
  );
  await page.goto("/");
  const row = page.locator("#saved-title");
  await expect(row).toBeVisible();
  expect(
    (await page.locator("#start").boundingBox())!.y + 48,
    "the start is not on the first screen",
  ).toBeLessThan(page.viewportSize()!.height);
  await row.focus();
  await page.keyboard.press("Enter");
  await checkAccessibility(page, "saved rides");
  expect(count, "asked for days before a ride is opened").toBe(0);
  await press(page, page.getByRole("button", { name: /^Klausen/ }), page.locator("#own-title"));
  const days = page.getByRole("group", { name: "This ride on each day" }).getByRole("button");
  await expect(days).toHaveCount(5);
  await expect(page.getByText("Calculated again since you opened it.")).toBeVisible();
  // The chosen day stays readable while it can't be tapped, which axe doesn't check.
  const chosen = page.locator(".days [aria-pressed=true]");
  await expect(chosen).toBeDisabled();
  for (const theme of THEMES) {
    const [text, readable] = await chosen.evaluate((one, theme) => {
      document.documentElement.dataset.theme = theme;
      const probe = document.body.appendChild(document.createElement("i"));
      probe.style.color = "var(--on-accent)";
      const colours = [getComputedStyle(one).color, getComputedStyle(probe).color];
      probe.remove();
      return colours;
    }, theme);
    expect(text, theme).toBe(readable);
  }
  await page.waitForTimeout(700); // Later, the browser blames the page.
  const top = async () => (await page.locator(".facts").first().boundingBox())!.y;
  const [before, shiftedBefore] = [await top(), await shifted(page)];
  answer();
  await expect(days.nth(1)).toContainText("Rain");
  await expect(days.nth(2)).toContainText("Ice possible");
  expect(await top()).toBe(before);
  expect(await shifted(page)).toBe(shiftedBefore);
  await checkAccessibility(page, "saved ride with its days");
  await days.nth(3).focus();
  await page.keyboard.press("Enter");
  await expect(days.nth(3)).toHaveAttribute("aria-pressed", "true");
  await expect(days.nth(3)).toBeFocused();
  await page.reload();
  await row.press("Enter");
  await press(page, page.getByRole("button", { name: /^Delete / }).last(), page.locator("#ride"));
  expect(wrong).toEqual([]);
});

test("fr4 the waypoints keep their place when the ride is calculated again", async ({ page }) => {
  const wrong = await prepare(page);
  await watchShifts(page);
  await search(page, true);
  await page.click("#show-unknown");
  await expect(page.locator(".holder").first()).toBeVisible();
  await expect(page.locator(".holder")).toHaveCount(0);
  await press(page, page.locator("[id^=open-]").first(), page.locator("#loop-title"));
  const named = (name: string | RegExp) => page.getByRole("button", { name });
  await press(page, named("Edit waypoints"), page.locator("#own-title"));
  await checkAccessibility(page, "waypoints");

  let isWrong = false;
  await page.route("**/api/rides", async (route) => {
    await new Promise((done) => setTimeout(done, 700)); // Later, the browser blames the page.
    const json = { detail: "No road connects these places." };
    await (isWrong ? route.fulfill({ status: 422, json }) : route.continue());
  });
  const ride = page.locator("section[aria-labelledby=own-title]");
  const list = page.locator("section[aria-labelledby=waypoints-title] > ol");
  const top = async () => (await list.boundingBox())!.y;
  const change = async (button: Locator) => {
    await button.focus();
    // At the edge, the page would follow the focus to the next row.
    await button.evaluate((one) => one.scrollIntoView({ block: "center" }));
    const before = await top();
    await page.keyboard.press("Enter");
    await expect(ride).toHaveAttribute("aria-busy", "true");
    await expect(ride).toHaveAttribute("aria-busy", "false");
    expect(await top(), "the waypoints move").toBe(before);
    expect(
      await page.evaluate(() => document.activeElement!.closest("li")),
      "focus",
    ).not.toBeNull();
  };
  const rows = list.locator(".name");
  // The buttons of a waypoint move no row.
  const places = () => rows.evaluateAll((all) => all.map((one) => one.getBoundingClientRect().y));
  await rows.first().focus();
  const placesBefore = await places();
  await page.keyboard.press("Enter");
  await expect(rows.first()).toHaveAttribute("aria-expanded", "true");
  expect(await places()).toEqual(placesBefore);
  await checkAccessibility(page, "waypoints, one of them chosen");
  await change(named(/^Move waypoint 1\b.* down/));
  await expect(page.getByText(/^Calculated again/)).toBeAttached();
  await expect(rows.nth(1)).toHaveAttribute("aria-expanded", "true");
  await change(named(/^Remove waypoint 2\b/));
  await rows.first().press("Enter");
  isWrong = true;
  await change(named(/^Remove waypoint 1\b/));
  await expect(page.getByRole("alert")).toBeInViewport({ ratio: 1 });
  await checkAccessibility(page, "waypoints after a change that no road allows");
  await press(page, named("All rides"), page.locator("#loops-title"));
  expect(wrong).toEqual([]);
});

test("fr25 fr50 qr6 qr19 the ways to navigate are in a menu, in one calm row", async ({ page }) => {
  const wrong = await prepare(page);
  await watchShifts(page);
  const isPhone = page.viewportSize()!.width < 640;
  // The narrowest panel
  await page.addInitScript(() => localStorage.setItem("dryline-panel", "320"));
  await search(page, true);
  await page.click("#show-unknown");
  await expect(page.locator(".holder").first()).toBeVisible();
  await expect(page.locator(".holder")).toHaveCount(0);
  await press(page, page.locator("[id^=open-]").first(), page.locator("#loop-title"));
  if (!isPhone) expect((await page.locator(".side").boundingBox())!.width).toBeLessThan(322);
  const named = (name: string | RegExp) => page.getByRole("button", { name });
  const row = page.locator(".more > button");
  const isRow = async (names: string[]) => {
    await expect(row).toHaveText(names);
    const boxes = await row.evaluateAll((all) =>
      all.map((one) => {
        const { y, width, height } = one.getBoundingClientRect();
        return { y, isBig: width >= 48 && height >= 48, isCut: one.scrollWidth > one.clientWidth };
      }),
    );
    expect(new Set(boxes.map(({ y }) => y)).size, "rows").toBe(1);
    expect(boxes.every(({ isBig, isCut }) => isBig && !isCut)).toBe(true);
  };
  await isRow([...(isPhone ? [] : ["Share"]), "Navigate", "Save"]);

  const button = named("Navigate");
  const menu = page.getByRole("group", { name: "Navigate" });
  // It gets its place in the first picture that shows it.
  const isInside = () =>
    expect(async () => {
      const [box, at] = [(await menu.boundingBox())!, (await button.boundingBox())!];
      const { width, height } = page.viewportSize()!;
      expect(box.x >= 0 && box.y >= 0).toBe(true);
      expect(box.x + box.width <= width && box.y + box.height <= height).toBe(true);
      expect(box.y + box.height <= at.y || box.y >= at.y + at.height, "covers its button").toBe(
        true,
      );
    }).toPass({ timeout: 2000 });
  await expect(menu).toBeHidden();
  await press(page, button, button);
  await expect(menu).toBeVisible();
  await isInside();
  await checkAccessibility(page, "menu to navigate");
  await page.keyboard.press("Escape");
  await expect(menu).toBeHidden();
  await expect(button).toBeFocused();

  await page.keyboard.press("Enter");
  await page.keyboard.press("Tab");
  await expect(named(/^Google Maps/)).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.locator("#open-title")).toBeFocused();
  await expect(menu).toBeHidden();
  await expect(page.getByText("Google gets this route.")).toBeVisible();
  await press(page, named("Cancel"), button);

  await page.keyboard.press("Enter");
  await press(page, named(/^GPX file/), page.locator("#save-title"));
  const file = page.waitForEvent("download");
  await press(page, named("I understand, save it"), button);
  expect((await file).suggestedFilename()).toMatch(/\.gpx$/);

  // By mouse or finger too, which doesn't give a button the focus in each browser
  await button.click();
  await isInside();
  await named(/^GPX file/).click();
  await expect(page.locator("#save-title")).toBeFocused();
  await press(page, named("Cancel"), button);
  await button.click();
  await page.locator("#loop-title").click();
  await expect(menu).toBeHidden();

  // It goes with its button, and doesn't stay over something else.
  await press(page, button, button);
  await page.keyboard.press("Shift+Tab");
  await expect(menu).toBeHidden();
  if (isPhone) {
    await page.setViewportSize({ width: 360, height: 420 });
    await button.evaluate((one) => one.scrollIntoView({ block: "center" }));
    await press(page, button, button);
    await isInside();
    const top = async () => (await button.boundingBox())!.y - (await menu.boundingBox())!.y;
    const before = await top();
    // Without scrolling, such as by a message above the row
    await page.locator(".title").evaluate((one) => (one.style.paddingBottom = "20px"));
    await expect.poll(top).toBe(before);
    await page.locator(".title").evaluate((one) => (one.style.paddingBottom = ""));
    await page.evaluate(() => scrollTo(0, document.body.scrollHeight));
    await expect(button).not.toBeInViewport();
    await expect(menu).toBeHidden();
    await page.setViewportSize({ width: 360, height: 740 });
  }

  await named("Save on this device").click();
  await isRow([...(isPhone ? [] : ["Share"]), "Navigate", "Saved"]);
  // The system fonts of some devices are wider.
  const space = (width: string) =>
    row.evaluateAll((all: HTMLElement[], width) => {
      for (const one of all) one.style.letterSpacing = width;
    }, width);
  await space("0.05em");
  await isRow([...(isPhone ? [] : ["Share"]), "Navigate", "Saved"]);
  await space("");
  const title = page.locator(".title");
  const { height } = (await title.boundingBox())!;
  await press(page, named("Edit waypoints"), page.locator("#own-title"));
  await expect(named("Edit waypoints")).toHaveCount(0);
  expect((await title.boundingBox())!.height, "the title changes its height").toBe(height);
  expect(wrong).toEqual([]);
});

test("fr14 a tap right after the order changed opens no other ride", async ({ page }) => {
  const wrong = await prepare(page);
  // The ride picked by hand comes first, and falls behind the others.
  await page.route("**/api/suggestions", async (route) => {
    const response = await route.fetch();
    const found = (await response.json()) as { loops: { forecast: { rank: number[] } }[] };
    found.loops.splice(1); // However many `content/` has near Zürich
    for (const { forecast } of found.loops) forecast.rank = forecast.rank.with(0, 9);
    await route.fulfill({ response, json: found });
  });
  let answer = () => {};
  const isAsked = new Promise<void>((resolve) => (answer = resolve));
  await page.route("**/api/generated", async (route) => {
    if (!(route.request().postDataJSON() as { include_unknown: boolean }).include_unknown)
      return route.abort();
    const response = await route.fetch();
    await isAsked;
    await route.fulfill({ response });
  });
  await search(page);
  await page.click("#show-unknown");
  const cards = page.locator("[id^=open-]");
  await expect(cards).toHaveCount(1);
  await cards.first().scrollIntoViewIfNeeded(); // The mouse only reaches what is in the window.
  const place = (await cards.first().boundingBox())!;
  const [x, y] = [place.x + 40, place.y + place.height / 2];
  await page.mouse.move(x, y);
  // As soon as another card is there, as a finger that was already on its way.
  await page.evaluate(() => {
    const list = document.querySelector("[id^=open-]")!.closest("ul")!;
    const first = list.querySelector("[id^=open-]")!.id;
    const all = window as unknown as { swapped: Promise<void> };
    all.swapped = new Promise((done) => {
      new MutationObserver(() => {
        if (list.querySelector("[id^=open-]")!.id !== first) done();
      }).observe(list, { childList: true, subtree: true });
    });
  });
  answer();
  await page.evaluate(() => (window as unknown as { swapped: Promise<void> }).swapped);
  await page.mouse.click(x, y);
  await page.waitForTimeout(700);
  await expect(page.locator("#loop-title")).toHaveCount(0);
  const name = await cards.first().locator(".heading-sm").innerText();
  await page.mouse.click(x, y);
  await expect(page.locator("#loop-title")).toContainText(name.split("\n").at(-1)!.trim());
  expect(wrong).toEqual([]);
});

test("qr6 what is on its way has a place, and nothing moves when it arrives", async ({ page }) => {
  const wrong = await prepare(page);
  await watchShifts(page);
  // Each answer waits until the test has looked at the placeholders.
  const hold = async (url: string | RegExp, answer: (route: Route) => Promise<void>) => {
    let release = () => {};
    const isReleased = new Promise<void>((resolve) => (release = resolve));
    await page.route(url, async (route) => {
      await isReleased;
      await answer(route);
    });
    return release;
  };
  /** Good enough for a surprise, which the days beyond the forecast never are. */
  const asDry = async (route: Route) => {
    const asked = { ...(route.request().postDataJSON() as object), include_unknown: true };
    const response = await route.fetch({ postData: asked });
    const found = (await response.json()) as { loops: { forecast: object }[] };
    const dry = { outlook: "dry", has_gaps: false, wet: null, parts: [] };
    for (const { forecast } of found.loops) Object.assign(forecast, dry);
    // The rarer case, with one more line on the screen.
    await route.fulfill({ response, json: { ...found, is_partial: true } });
  };
  const top = async (one: Locator) => (await one.boundingBox())!.y;

  await page.route("**/api/suggestions", asDry);
  const makeRides = await hold("**/api/generated", asDry);
  const drawHeights = await hold("**/profile.json*", (route) => route.fallback());
  await search(page, true, "#surprise");
  const coming = page.locator("#loops-title");
  await expect(coming).toBeFocused();
  await expect(coming).toHaveText("Looking for your ride…");
  await checkAccessibility(page, "looking for a surprise");
  const back = page.getByRole("button", { name: "Back to the form" });
  const places = [await top(back), await top(coming)];
  let before = await shifted(page);
  makeRides();
  const title = page.locator("#loop-title");
  await expect(title).toBeFocused();
  await expect(page.getByText("Some rides couldn't be loaded")).toBeVisible();
  expect([await top(back), await top(title)], "the ride isn't in its place").toEqual(places);
  expect(await shifted(page), "something moves when the surprise arrives").toBe(before);

  const isPhone = page.viewportSize()!.width < 640;
  if (isPhone) await press(page, page.locator("#show-map"), page.locator("#close-map"));
  const heights = page.locator(".plot > .placeholder");
  await expect(heights).toBeVisible();
  await checkAccessibility(page, "looking for the heights");
  const box = await heights.boundingBox();
  before = await shifted(page);
  drawHeights();
  const drawn = page.locator(".plot > svg").first();
  await expect(drawn).toBeVisible();
  expect(await drawn.boundingBox(), "the heights have another place").toEqual(box);
  expect(await shifted(page), "something moves when the heights arrive").toBe(before);
  if (isPhone) await press(page, page.locator("#close-map"), page.locator("#show-map"));

  const findStations = await hold("**/api/shared-stops", (route) => route.continue());
  await press(page, page.locator("#share"), page.locator("#sharing-title"));
  await expect(page.locator(".stations > .placeholder")).toHaveCount(3);
  await checkAccessibility(page, "looking for fuel stations");
  const below = page.locator("#meeting-time");
  const place = await top(below);
  before = await shifted(page);
  findStations();
  await expect(page.locator(".stations > .placeholder")).toHaveCount(0);
  expect(await top(below), "the time moves when the stations arrive").toBe(place);
  expect(await shifted(page), "something moves when the stations arrive").toBe(before);
  expect(wrong).toEqual([]);
});

test("fr2 the first rides come early, and nothing moves when the others arrive", async ({
  page,
}) => {
  const wrong = await prepare(page);
  await watchShifts(page);
  // The real answer, in two lines like in the Alps. The second one waits for the test.
  await page.addInitScript(() => {
    const real = window.fetch;
    window.fetch = async (url, options) => {
      if (url !== "/api/generated") return real(url, options);
      const asked = { ...JSON.parse(options!.body as string), include_unknown: true };
      const response = await real(url, { ...options, body: JSON.stringify(asked) });
      const all = JSON.parse(await response.text());
      const line = (part: object) =>
        new TextEncoder().encode(`${JSON.stringify({ ...all, ...part })}\n`);
      const body = new ReadableStream({
        start(to) {
          to.enqueue(line({ loops: all.loops.slice(0, 2), has_more: true, best_days: null }));
          (window as unknown as { finish: () => void }).finish = () => {
            to.enqueue(line({ loops: all.loops.slice(2) }));
            to.close();
          };
        },
      });
      return new Response(body);
    };
  });
  await search(page);
  await expect(page.getByText("2 so far. Looking for more rides…")).toBeVisible();
  const cards = page.locator("[id^=open-]");
  const count = await cards.count();
  await checkAccessibility(page, "list with the first rides");
  await cards.nth(count - 1).focus();
  // Where they are in the list, because a phone scrolls to the focus.
  const places = () =>
    cards.evaluateAll(
      (all, count) =>
        all
          .slice(0, count)
          .map((card) => [card.id, card.getBoundingClientRect().top + scrollY].join()),
      count,
    );
  const before = [await places(), await shifted(page)];
  await page.evaluate(() => (window as unknown as { finish: () => void }).finish());
  await expect(page.locator(".holder")).toHaveCount(0);
  await expect(page.getByText(/Newest last\./)).toBeVisible();
  expect(await cards.count()).toBeGreaterThan(count);
  expect([await places(), await shifted(page)], "the first rides move").toEqual(before);
  await expect(cards.nth(count - 1)).toBeFocused();
  await checkAccessibility(page, "list with rides from later");
  expect(wrong).toEqual([]);
});

type Box = { x: number; y: number; width: number; height: number };

test("fr21 the closed passes are on the map, and rides over them can be planned", async ({
  page,
}) => {
  const wrong = await prepare(page);
  await watchShifts(page);
  // Made up, because the real ones open again.
  const closed = [
    { name: "Nearpass", lon: 8.7, lat: 47.2 },
    { name: "Farpass", lon: 8.67, lat: 46.66 },
    { name: "Outside", lon: 6.2, lat: 46.2 },
  ].map((pass) => ({
    ...pass,
    status: "closed",
    source: "https://example.org/pass",
    date: "2026-12-20",
  }));
  const ban = {
    when: "on Sundays and public holidays, 09:00 to 16:00",
    source: "https://example.org/ban",
    date: "2026-12-20",
    arrival: null,
  };
  let free = ""; // The day without the ban, once there was a search on another one
  await page.route("**/api/{suggestions,generated}", async (route) => {
    const response = await route.fetch();
    const answers = (await response.text()).trim().split("\n");
    const { include_closed: isAhead, include_unknown, date } = route.request().postDataJSON();
    free ||= new Date(Date.parse(date) + 864e5).toISOString().slice(0, 10);
    const banned = {
      ...closed[0],
      name: "Banpass",
      status: "unknown",
      ban: { ...ban, next_day: free },
    };
    const passes_closed = date === free ? closed : [...closed, banned];
    const avoids_unknown = !isAhead && !include_unknown;
    const told = answers.map((one) => {
      const answer = JSON.parse(one);
      if (isAhead && answer.loops[0]) answer.loops[0].passes = [{ ...closed[0], expires: null }];
      return JSON.stringify({ ...answer, passes_closed, avoids_unknown });
    });
    await route.fulfill({ response, body: told.join("\n") });
  });
  await search(page);
  const plan = page.getByRole("button", { name: "Plan with closed passes" });
  await expect(plan).toBeVisible();
  await expect(page.getByRole("button", { name: "Include unknown passes" })).toBeVisible();
  await expect(page.locator(".holder")).toHaveCount(0);

  const title = page.locator("#loops-title");
  await press(page, page.locator("#plan-closed"), title);
  await expect(page.getByText("Closed passes included")).toBeVisible();
  await expect(page.locator(".holder")).toHaveCount(0);
  await expect(title).toHaveText(/also over closed passes/);
  await expect(page.getByText("Closed: Nearpass").first()).toBeVisible();
  await expect(plan).toHaveCount(0);
  await checkAccessibility(page, "list with closed passes");
  await press(page, page.locator("#leave-closed"), title);
  await expect(plan).toBeVisible();
  await expect(page.locator(".holder")).toHaveCount(0);

  await press(page, page.locator("#show-unknown"), title);
  const included = page.getByText("Unknown passes included");
  await expect(included).toBeVisible();
  await expect(page.locator(".holder")).toHaveCount(0);
  await checkAccessibility(page, "list with unknown passes");
  const today = page.locator(".warning", { hasText: "Closed on this day" });
  await expect(today).toContainText("Banpass: on Sundays and public holidays, 09:00 to 16:00");
  await press(page, page.locator("#other-day"), title); // FR61
  await expect(today).toHaveCount(0);
  await expect(page.locator(".holder")).toHaveCount(0);
  await page.getByRole("button", { name: "Change", exact: true }).click();
  await page.getByRole("button", { name: "Find rides" }).click(); // The choice stays (FR22).
  await expect(included).toBeVisible();
  await expect(page.locator(".holder")).toHaveCount(0);
  await press(page, page.locator("#leave-unknown"), title);
  await expect(included).toHaveCount(0);
  await expect(page.locator(".holder")).toHaveCount(0);

  expect(wrong).toEqual([]);
  // Some browsers have no map without a screen.
  if (!(await page.evaluate(() => !!document.createElement("canvas").getContext("webgl2")))) return;
  if (page.viewportSize()!.width < 640)
    await press(page, page.locator("#show-map"), page.locator("#close-map"));
  const [map, inside] = [page.locator(".map:has(> .canvas)"), page.locator(".map > .canvas")];
  expect((await inside.boundingBox())!.height).toBe((await map.boundingBox())!.height);
  const sign = page.getByRole("button", { name: /^Farpass closed, as of/ });
  // Also one that is outside of what the map shows
  const far = page.getByRole("button", { name: /^Outside closed, as of/ });
  await far.focus();
  await page.keyboard.press("Shift+Tab");
  await page.keyboard.press("Tab");
  await expect(far).toBeFocused();
  const isInside = (inner: Box, outer: Box) =>
    inner.x >= outer.x &&
    inner.y >= outer.y &&
    inner.x + inner.width <= outer.x + outer.width &&
    inner.y + inner.height <= outer.y + outer.height;
  const canvas = (await page.locator(".map .canvas").boundingBox())!;
  expect(isInside((await far.boundingBox())!, canvas)).toBe(true);
  const before = await shifted(page);
  const source = page.getByRole("link", { name: "Source for Farpass" });
  await press(page, sign, source);
  await expect(source).toHaveAccessibleDescription("Passes without a sign can be closed too.");
  await expect(page.getByText("Passes without a sign can be closed too.")).toBeVisible();
  await checkAccessibility(page, "a closed pass on the map");
  expect(await shifted(page), "something moves when a sign opens").toBe(before);
  await page.keyboard.press("Escape");
  await expect(sign).toBeFocused();
  expect(wrong).toEqual([]);
});

const NOW = "2027-07-03T12:00:00+02:00";
const at = (time: string) => `2027-07-03T${time}:00+02:00`;
/** Made up, so that the test doesn't depend on the weather, the season, or the time of the day. */
function rideWith(id: string, departure: string, back: string, storm = false) {
  const part = {
    ...{ rain: 0, least_rain: 0, rain_probability: 5, temperature: 14, warmest: 18, gusts: 15 },
    ...{ wind: 8, wind_from: 250, sun: "sunny", ice: false, strong_gusts: false },
    ...{ thunderstorm: false, is_complete: true },
  };
  const wet = { ...part, rain: 4.2, least_rain: 1, rain_probability: 70, thunderstorm: true };
  const pass = { name: "Klausen", status: "open", source: "https://example.org/pass" };
  return {
    ...{ id, name: "Direct way", description: "", draft: false, metres: 120_000 },
    ...{
      riding_seconds: id === "direct" ? 7200 : 10_800,
      break_seconds: 1800,
      unknown_heights: [],
      possible_closures: [],
    },
    ...{ disruptions: [], closed_road: null, waypoints: [], fuel: null },
    passes: [{ ...pass, date: "2027-07-01", expires: "2027-07-31", lon: 8.85, lat: 46.87 }],
    places: [
      {
        ...{ kind: "fuel", name: "Shell", lon: 8.64, lat: 46.88, metres: 20_000 },
        ...{ opening_hours: "24/7", is_open: true },
      },
    ],
    line: [
      [8.65, 47.02],
      [8.85, 46.87],
      [8.54, 47.38],
    ],
    forecast: {
      ...{ departure, back, outlook: storm ? "over" : "dry", over: storm ? ["rain"] : [] },
      ...{ is_old: false, has_gaps: false, is_beyond: false, fetched: at("11:30") },
      ...{ top_height: 1948, top_temperature: 14, wet: null, sunset: null, sunrise: null },
      rank: [storm ? 2 : 0, 0, storm ? 1 : 0, 0, 0, 0],
      parts: [
        { ...(storm ? wet : part), from_metres: 0, to_metres: 60_000 },
        { ...part, from_metres: 60_000, to_metres: 120_000 },
      ].map((one) => ({ ...one, earliest: at("12:45"), latest: at("13:15") })),
    },
  };
}
const answerWith = (...loops: object[]) => ({
  ...{ loops, shortest: null, closed: [], unknown: [], avoids_unknown: false, available: 1 },
  closures_checked: at("11:55"),
});

test("fr20 at a stop, the answer comes slowly, and nothing moves", async ({ page, context }) => {
  const wrong = await prepare(page);
  await watchShifts(page);
  await context.grantPermissions(["geolocation"]);
  await context.setGeolocation({ longitude: 8.65, latitude: 47.02 });
  await page.clock.setFixedTime(NOW);
  let release = () => {};
  let isFailing = false;
  let isStormy = true;
  const isOpened = { is: false };
  await page.route("**/api/{rides,generated,days}", async (route) => {
    const url = route.request().url();
    if (url.endsWith("/days")) return route.fulfill({ json: [] });
    if (!isOpened.is)
      // A shared ride, before the stop
      return route.fulfill({ json: answerWith(rideWith("own", at("10:00"), at("16:00"))) });
    if (url.endsWith("/rides") && !(route.request().postDataJSON() as { back: unknown }).back)
      await new Promise<void>((resolve) => (release = resolve));
    if (isFailing) return route.abort();
    const isWay = url.endsWith("/generated");
    const back = isWay ? "14:10" : "15:30";
    const json = answerWith(
      rideWith(isWay ? "direct" : "own", at("12:00"), at(back), isStormy && !isWay),
    );
    await route.fulfill({ json });
  });

  const ride = {
    ...{ start: { name: "Zürich main station", position: [8.5402, 47.3782] }, end: null },
    ...{ date: "2027-07-03", leave: "10:00", back: "17:00", maxRidingMinutes: 360 },
    ...{ breakMinutes: null, fuel: null, limits: { rain: 0, temperature: 5, gusts: 60 } },
    roads: { curviness: "most", motorways: false, tolls: true, unpaved: false },
  };
  const own = {
    ...{ name: "Klausen", publicName: "Klausen", end: null, privatePlaces: [], notes: [] },
    waypoints: [{ name: "Klausen", position: [8.85, 46.87], isPublic: true }],
  };
  const saved = {
    ...{ id: "one", name: "Klausen", isFavourite: true, loaded: at("08:40"), hash: null },
    found: answerWith(rideWith("own", at("10:00"), at("16:00"))),
    plan: { own, ride },
  };
  await page.addInitScript(
    (saved) => localStorage.setItem("dryline-rides", JSON.stringify([saved])),
    saved,
  );
  await page.goto("/");
  isOpened.is = true;
  const title = page.locator("#trip-title");
  const named = (name: string | RegExp) => page.getByRole("button", { name });
  const card = named("Check the rest of the ride");
  await expect(card).toBeVisible();
  await checkAccessibility(page, "start during a ride");
  await press(page, card, title);
  await expect(title).toHaveText("Check the weather before you go on");
  await checkAccessibility(page, "stop before the check");

  const head = page.locator("[aria-labelledby=trip-title] > .head");
  /** Presses it, and looks at the screen while it waits and when the answer is there. */
  const check = async (button: Locator) => {
    await button.focus();
    const before = await shifted(page);
    await page.keyboard.press("Enter");
    await expect(head.locator("p")).toHaveText("Checking…");
    await expect(button).toBeFocused();
    await page.waitForTimeout(700); // Later, the browser blames the page.
    const place = await head.evaluate((one) => one.clientHeight);
    expect(await shifted(page), "something moves while it checks").toBe(before);
    release();
    await expect(title).toBeFocused();
    await expect(title).toBeInViewport({ ratio: 1 });
    expect(await head.evaluate((one) => one.clientHeight)).toBe(place);
    expect(await shifted(page), "something moves when the answer arrives").toBe(before);
    await expect(head).toBeInViewport({ ratio: 1 });
  };
  await check(page.locator("div.bar .primary"));
  await expect(title).toHaveText("Thunderstorm on the Klausen around 12:45");
  const [first, second] = [0, 1].map((i) => page.getByRole("radio").nth(i));
  await expect(first!).toBeChecked();
  await checkAccessibility(page, "stop with a storm ahead");
  const bar = page.locator("div.bar");
  const height = (await bar.boundingBox())!.height;
  await first!.focus();
  await page.keyboard.press("ArrowDown");
  await expect(second!).toBeChecked();
  await expect(named("Go on as planned")).toBeVisible();
  expect((await bar.boundingBox())!.height, "the bar changes its height").toBe(height);
  await page.keyboard.press("ArrowUp");
  await press(page, named("Take the shorter way"), named("Save GPX file"));
  await checkAccessibility(page, "stop with the way for the navigation");

  isFailing = true;
  await check(named("Check again"));
  await expect(title).toHaveText(/^No connection/);
  await checkAccessibility(page, "stop without a network");
  isFailing = isStormy = false;
  await check(page.locator("div.bar .primary"));
  await expect(title).toHaveText("Dry all the way home");
  await checkAccessibility(page, "stop with a dry way home");
  await press(page, named("Open in navigation"), named("Save GPX file"));
  await expect(named("Google Maps")).toBeVisible();
  await checkAccessibility(page, "stop with the rest of the ride for the navigation");
  isOpened.is = false;
  /** Sharing isn't, during a ride. */
  const isMain = async () => {
    const main = page.locator(".primary").filter({ visible: true });
    await expect(main).toHaveText(["Check from here"]);
    const buttons = main.or(page.locator("#show-map")).filter({ visible: true });
    for (const button of await buttons.all()) {
      const lines = await button.evaluate((one) => {
        const text = document.createRange();
        text.selectNodeContents(one);
        return new Set([...text.getClientRects()].map(({ y }) => y)).size;
      });
      expect(lines, "lines of a button").toBe(1);
    }
    const others = page.locator(".more > button");
    const rows = await others.evaluateAll((all) => all.map((one) => one.getBoundingClientRect().y));
    expect(new Set(rows).size, "rows of the others").toBe(1);
    const { width, y } = (await main.boundingBox())!;
    if (page.viewportSize()!.width < 640)
      expect(y, "beside the map").toBe((await page.locator("#show-map").boundingBox())!.y);
    else expect(width, "it has no row of its own").toBeGreaterThan(300);
  };
  await press(page, named("Whole ride"), page.locator("#own-title"));
  await expect(page.getByText("Calculated again since you opened it.")).toBeVisible();
  await isMain();
  await checkAccessibility(page, "own ride during the ride");
  await named("Change times").click();
  await expect(card).toBeVisible();

  // The same from a link, whose error was out of sight before (#231).
  const link = toLink(
    {
      ...{ name: "Sunday ride", meeting: "Zürich main station", end: null, date: "2027-07-03" },
      ...{ time: "10:00", breakMinutes: null, isFromLoop: true },
      roads: { curviness: "most", motorways: false, tolls: true, unpaved: false },
      stops: [
        [8.54, 47.378],
        [8.85, 46.87],
        [8.54, 47.378],
      ],
    },
    new URL("/", page.url()).href,
  );
  await page.goto(link);
  await expect(page.locator("#shared-title")).toBeFocused(); // The ride before has the same button.
  const update = named("Check from here");
  await expect(update).toBeEnabled();
  await isMain();
  await checkAccessibility(page, "shared ride during the ride");
  isOpened.is = isFailing = true;
  await press(page, update, title);
  await check(page.locator("div.bar .primary"));
  await expect(title).toHaveText(/^No connection/);
  isOpened.is = false;
  await press(page, named("Whole ride"), page.locator("#shared-title"));
  expect(wrong).toEqual([]);
});

test("fr62 chosen passes with the keyboard and on the map, and the rides over them", async ({
  page,
}) => {
  const wrong = await prepare(page);
  await watchShifts(page);
  await page.goto("/");
  await press(page, page.getByRole("button", { name: "Plan a ride" }), page.locator("#start"));
  await page.keyboard.type("Bahnhofplatz 1 Zürich");
  await expect(page.locator("#start-0")).toBeVisible();
  await page.keyboard.press("Enter");
  await page.fill("#date", DAY);
  await page.fill("#leave", "09:00");
  await page.fill("#back", "17:00");
  await press(page, page.locator("#options"), page.locator("#options"));
  const kinds = page.getByRole("radio");
  await kinds.first().focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("radio", { name: "A to B" })).toBeChecked();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("radio", { name: "Passes" })).toBeChecked();

  const field = page.locator("#passes");
  const chip = (name: string) => page.getByRole("button", { name: `Remove ${name}` });
  for (const name of ["Ricken", "Sattelegg", "Etzel"]) {
    await field.focus();
    await page.keyboard.type(name);
    await expect(page.locator("#passes-0")).toHaveText(name);
    if (name === "Etzel") await checkAccessibility(page, "form while looking for a pass");
    await page.keyboard.press("Enter");
    await expect(chip(name)).toBeVisible();
    await expect(field).toBeFocused();
  }
  await checkAccessibility(page, "form with chosen passes");
  await press(page, chip("Sattelegg"), chip("Etzel"));

  if (page.viewportSize()!.width < 640) {
    const open = page.getByRole("button", { name: "Map: choose the passes there" });
    await press(page, open, page.locator("#close-map"));
    await expect(page.locator(".top [role=status]")).toHaveText("2 chosen: Ricken, Etzel");
    await checkAccessibility(page, "map with the passes");
    await press(page, page.locator("#close-map"), open);
  }

  await press(page, page.locator("#find"), page.locator("#loops-title"));
  const unknown = page.locator("#show-unknown");
  await expect(page.locator(".holder")).toHaveCount(0);
  if (await unknown.count()) {
    await checkAccessibility(page, "list without the chosen passes");
    await press(page, unknown, page.locator("#loops-title"));
    await expect(page.locator(".holder")).toHaveCount(0);
  }
  const card = page.locator("[id^=open-passes]").first();
  await expect(card).toContainText(/Ricken|Etzel/);
  await checkAccessibility(page, "list over chosen passes");
  await press(page, card, page.locator("#loop-title"));
  await checkAccessibility(page, "ride over chosen passes");
  expect(wrong).toEqual([]);
});
