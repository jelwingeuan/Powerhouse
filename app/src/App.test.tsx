import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import App from "./App";

test("before the core answers it says blind, not a stale screen", () => {
  render(<App />);
  expect(screen.getByRole("status").textContent).toBe("◌ Blind · core not reachable");
  expect(screen.getByText("Analysis and education, not financial advice.")).toBeTruthy();
});
