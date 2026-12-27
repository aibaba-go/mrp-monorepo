import { useLanguage } from "@mrp/ui";
import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";

import { App } from "./App";
import { catalog } from "./i18n";

function backend(answer: () => Promise<Response>) {
  const fetch = vi.fn(answer);
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

const ready = async () =>
  Response.json({ status: "ok", version: "abc123", database: "ok", draining: false });

beforeEach(() => act(() => useLanguage.getState().setLang("en")));
afterEach(() => vi.unstubAllGlobals());

it("AC-PLAT-11 shows that the system runs, and its version", async () => {
  backend(ready);
  render(<App />);
  expect(await screen.findByText("The system is running")).toBeInTheDocument();
  expect(screen.getByText("Version abc123")).toBeInTheDocument();
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(catalog.en["home.title"]);
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it("AC-PLAT-12 says that the server cannot be reached, and Retry recovers", async () => {
  const fetch = backend(async () => {
    throw new TypeError("Failed to fetch");
  });
  render(<App />);
  expect(await screen.findByText("Cannot reach the server")).toBeInTheDocument();
  fetch.mockImplementation(ready);
  await userEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("The system is running")).toBeInTheDocument();
});

it("AC-PLAT-13 switches the whole page to Thai", async () => {
  backend(ready);
  render(<App />);
  await screen.findByText("The system is running");
  await userEvent.click(screen.getByRole("combobox", { name: "Language" }));
  await userEvent.click(await screen.findByTitle("ไทย"));
  expect(await screen.findByText("ระบบทำงานปกติ")).toBeInTheDocument();
  expect(document.documentElement.lang).toBe("th");
  expect(localStorage.getItem("mrp.lang")).toBe("th");
});
