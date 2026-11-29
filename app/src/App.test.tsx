import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import App from "./App";

test("shows the name and the disclaimer", () => {
  render(<App />);
  expect(screen.getByRole("heading", { name: "Powerhouse" })).toBeTruthy();
  expect(screen.getByText("Analysis and education, not financial advice.")).toBeTruthy();
});
