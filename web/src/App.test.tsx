import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";

import { App } from "./App";

test("the dashboard shows its name", () => {
  render(<App />);

  expect(screen.getByRole("heading", { name: "Nudge" })).toBeDefined();
});
