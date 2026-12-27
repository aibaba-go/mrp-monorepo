import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { createLanguageStore, fromBrowser } from "./language";

beforeEach(() => localStorage.clear());
afterEach(() => vi.restoreAllMocks());

it.each([
  ["th-TH", "th"],
  ["TH", "th"],
  ["zh-CN", "zh"],
  ["en-GB", "en"],
  ["ja-JP", "en"],
  [undefined, "en"],
])("browser language %s gives %s", (tag, lang) => {
  expect(fromBrowser(tag)).toBe(lang);
});

it("AC-PLAT-13 the chosen language is kept after a reload", () => {
  const first = createLanguageStore();
  expect(first.getState().lang).toBe("en"); // jsdom: en-US
  first.getState().setLang("th");
  expect(createLanguageStore().getState().lang).toBe("th");
});

it("an unknown stored value is ignored", () => {
  localStorage.setItem("mrp.lang", "xx");
  expect(createLanguageStore().getState().lang).toBe("en");
});

it("works when the browser blocks storage", () => {
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
    throw new Error("blocked");
  });
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
    throw new Error("blocked");
  });
  const store = createLanguageStore();
  store.getState().setLang("zh");
  expect(store.getState().lang).toBe("zh");
});
