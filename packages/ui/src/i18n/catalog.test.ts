import { expect, it } from "vitest";

import { catalogProblems, translate } from "./catalog";
import { uiCatalog } from "./messages";

it("the shared texts are complete", () => {
  expect(catalogProblems(uiCatalog)).toEqual([]);
});

it("AC-PLAT-14 a missing translation is reported by name", () => {
  expect(
    catalogProblems({
      en: { save: "Save", rows: "{n} rows" },
      th: { rows: "แถว" },
      zh: { save: " ", rows: "{n} 行", old: "旧" },
    }),
  ).toEqual([
    "th: save: missing",
    "th: rows: placeholders differ",
    "zh: save: missing",
    "zh: old: not in English",
  ]);
});

it("fills in variables", () => {
  const catalog = { en: { rows: "{n} rows" }, th: { rows: "{n}" }, zh: { rows: "{n} 行" } };
  expect(translate(catalog, "zh", "rows", { n: 3 })).toBe("3 行");
});
