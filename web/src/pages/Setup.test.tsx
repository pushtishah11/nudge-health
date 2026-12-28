import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";

import { EMPTY_TODAY, fakeApi, renderAt } from "../test/helpers";
import { CONSENT_TEXT } from "./Setup";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const CATALOG = {
  core: [
    { key: "bloating", label: "Bloating" },
    { key: "gas", label: "Gas" },
  ],
  packs: [
    { key: "pcos", name: "PCOS", symptoms: [{ key: "acne", label: "Acne" }, { key: "pelvic_pain", label: "Pelvic pain" }] },
    { key: "thyroid", name: "Thyroid", symptoms: [{ key: "dry_skin", label: "Dry skin" }] },
  ],
};
const NEW_USER = { id: "u1", email: "made-up@example.com", name: null, timezone: "Asia/Kolkata", set_up: false };
const USER = { ...NEW_USER, name: "Asha", set_up: true };

function setUp(onboarding: Parameters<typeof fakeApi>[0][string] = { status: 200, body: USER }) {
  const calls = fakeApi({
    ...EMPTY_TODAY,
    "GET /auth/me": { status: 200, body: NEW_USER },
    "GET /catalog": { status: 200, body: CATALOG },
    "POST /onboarding": onboarding,
  });
  renderAt("/setup");
  return calls;
}

const finish = () => screen.getByRole("button", { name: "Finish setup" });
const agree = () => userEvent.click(screen.getByLabelText("I agree to Nudge storing and using my health data this way."));
const sent = (calls: ReturnType<typeof fakeApi>) => calls.find((c) => c.path === "/onboarding")?.body;
const ticked = (label: string) => (screen.getByLabelText(label) as HTMLInputElement).checked;

test("consent comes first, in full, and setup can't finish without it", async () => {
  setUp();

  expect(await screen.findByText(CONSENT_TEXT[1]!)).toBeDefined();
  for (const line of CONSENT_TEXT) expect(screen.getByText(line)).toBeDefined();
  expect(finish()).toHaveProperty("disabled", true);
  await agree();
  expect(finish()).toHaveProperty("disabled", false);
});

test("the core symptoms start ticked and the packs start off", async () => {
  setUp();
  await screen.findByText("Bloating");

  expect([ticked("Bloating"), ticked("Gas"), ticked("Acne"), ticked("Dry skin")]).toEqual([true, true, false, false]);
  const pcos = within(screen.getByRole("group", { name: "PCOS" }));
  expect(pcos.getByLabelText("Not for me")).toHaveProperty("checked", true);
});

test("choosing a pack ticks its symptoms, and turning it off unticks them", async () => {
  setUp();
  await screen.findByText("Bloating");
  const pcos = within(screen.getByRole("group", { name: "PCOS" }));

  await userEvent.click(pcos.getByLabelText("Yes, diagnosed"));
  expect([ticked("Acne"), ticked("Pelvic pain"), ticked("Dry skin")]).toEqual([true, true, false]);

  // Untick one, then switch to suspected: the choice is kept.
  await userEvent.click(screen.getByLabelText("Acne"));
  await userEvent.click(pcos.getByLabelText("Not diagnosed, but I'd like to track it"));
  expect([ticked("Acne"), ticked("Pelvic pain")]).toEqual([false, true]);

  await userEvent.click(pcos.getByLabelText("Not for me"));
  expect([ticked("Acne"), ticked("Pelvic pain")]).toEqual([false, false]);
});

test("finishing sends exactly what was chosen, then goes home", async () => {
  const calls = setUp();
  await screen.findByText("Bloating");

  await agree();
  await userEvent.type(screen.getByLabelText("What should Nudge call you? (optional)"), "  Asha ");
  await userEvent.selectOptions(screen.getByRole("combobox"), "Europe/London");
  await userEvent.click(within(screen.getByRole("group", { name: "Thyroid" })).getByLabelText("Not diagnosed, but I'd like to track it"));
  // PCOS on and off again: it isn't sent.
  const pcos = within(screen.getByRole("group", { name: "PCOS" }));
  await userEvent.click(pcos.getByLabelText("Yes, diagnosed"));
  await userEvent.click(pcos.getByLabelText("Not for me"));
  await userEvent.click(screen.getByLabelText("Gas"));
  // Unticked and ticked again, so it was chosen last but is sent in order.
  await userEvent.click(screen.getByLabelText("Bloating"));
  await userEvent.click(screen.getByLabelText("Bloating"));
  await userEvent.click(finish());

  // The gate sees the person is set up now and takes them to Today.
  expect(await screen.findByRole("heading", { name: "Today" })).toBeDefined();
  expect(screen.getByTestId("address").textContent).toBe("REPLACE /");
  expect(sent(calls)).toEqual({
    consent: true,
    name: "Asha",
    timezone: "Europe/London",
    // Not touched, so off: on is only ever the person's own choice.
    nudge_on: false,
    nudge_at: "21:00",
    packs: [{ key: "thyroid", status: "suspected" }],
    symptoms: ["bloating", "dry_skin"],
  });
});

test("the evening check-in starts off at 9pm, and is sent as chosen", async () => {
  const calls = setUp();
  await screen.findByText("Bloating");
  const nudge = within(screen.getByRole("group", { name: "Evening check-in" }));
  expect(nudge.getByLabelText("Ask me how my day was each evening")).toHaveProperty("checked", false);
  expect(nudge.getByLabelText("At (your time)")).toHaveProperty("value", "21:00");

  await agree();
  await userEvent.click(nudge.getByLabelText("Ask me how my day was each evening"));
  fireEvent.change(nudge.getByLabelText("At (your time)"), { target: { value: "20:30" } });
  await userEvent.click(finish());

  expect(await screen.findByRole("heading", { name: "Today" })).toBeDefined();
  expect(sent(calls)).toMatchObject({ nudge_on: true, nudge_at: "20:30" });
});

test("the browser's time zone is chosen to start with, even if the list leaves it out", async () => {
  // Some browsers' lists leave out zones like UTC, or name India's
  // Asia/Calcutta rather than Asia/Kolkata. The API accepts both.
  vi.spyOn(Intl.DateTimeFormat.prototype, "resolvedOptions").mockReturnValue({
    ...new Intl.DateTimeFormat().resolvedOptions(),
    timeZone: "UTC",
  });
  setUp();

  expect(await screen.findByRole("combobox")).toHaveProperty("value", "UTC");
});

test("no name is sent as none, and the browser's zone as it is", async () => {
  const calls = setUp();
  await screen.findByText("Bloating");

  await agree();
  await userEvent.click(finish());

  await screen.findByRole("heading", { name: "Today" });
  expect(sent(calls)).toMatchObject({
    name: null,
    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    packs: [],
  });
});

test("it can't be sent twice while saving", async () => {
  let answer: (response: Response) => void = () => {};
  vi.stubGlobal("fetch", vi.fn((url: string) =>
    url === "/api/onboarding"
      ? new Promise<Response>((resolve) => { answer = resolve; })
      : Promise.resolve(new Response(JSON.stringify(url === "/api/catalog" ? CATALOG : url.startsWith("/api/messages") ? [] : NEW_USER))),
  ));
  renderAt("/setup");
  await screen.findByText("Bloating");

  await agree();
  await userEvent.click(finish());

  expect(finish()).toHaveProperty("disabled", true);
  answer(new Response(JSON.stringify(USER)));
  expect(await screen.findByRole("heading", { name: "Today" })).toBeDefined();
});

test("if setup was already done, it asks again and goes home", async () => {
  setUp();
  await screen.findByText("Bloating");
  // Done meanwhile, e.g. in another tab.
  const calls = fakeApi({
    "POST /onboarding": { status: 409, body: { detail: "Setup is already done" } },
    "GET /auth/me": { status: 200, body: USER },
    ...EMPTY_TODAY,
  });

  await agree();
  await userEvent.click(finish());

  expect(await screen.findByRole("heading", { name: "Today" })).toBeDefined();
  // Then Today loads its conversation.
  expect(calls.map((c) => `${c.method} ${c.path}`).slice(0, 2)).toEqual(["POST /onboarding", "GET /auth/me"]);
});

test.each([
  [{ status: 422, body: { detail: "Unknown timezone: Mars/Base" } }, "Some of this couldn't be saved. Please check it and try again."],
  ["offline" as const, "Couldn't reach Nudge. Check your connection and try again."],
])("a failure to save says so and the form stays", async (answer, message) => {
  setUp(answer);
  await screen.findByText("Bloating");

  await agree();
  await userEvent.click(finish());

  expect(await screen.findByRole("alert")).toHaveProperty("textContent", message);
  expect(finish()).toHaveProperty("disabled", false);
  expect(ticked("Bloating")).toBe(true);
});

test("if the list can't load, it can be tried again", async () => {
  fakeApi({ "GET /auth/me": { status: 200, body: NEW_USER }, "GET /catalog": "offline" });
  renderAt("/setup");

  expect(await screen.findByRole("alert")).toHaveProperty("textContent", "Couldn't load the list of symptoms.");
  fakeApi({ "GET /auth/me": { status: 200, body: NEW_USER }, "GET /catalog": { status: 200, body: CATALOG } });
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));

  expect(await screen.findByText("Bloating")).toBeDefined();
});
