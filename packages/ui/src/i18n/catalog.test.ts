import { expect, it } from "vitest";

import { errorCatalog } from "../errors/messages";
import { checkCatalog } from "../test/translations";
import { catalogProblems, missingTranslations, translate, type Catalog } from "./catalog";
import { uiCatalog } from "./messages";

it("the shared texts are complete", () => {
  checkCatalog(uiCatalog);
  checkCatalog(errorCatalog);
});

const incomplete: Catalog<string> = {
  en: { save: "Save", rows: "{n} rows" },
  th: { rows: "แถว" },
  zh: { save: " ", rows: "{n} 行", old: "旧" },
};

it("AC-PLAT-14 English is shown where a translation is missing, and the check names it", () => {
  expect(translate(incomplete, "th", "save")).toBe("Save");
  expect(translate(incomplete, "zh", "save")).toBe("Save");
  expect(missingTranslations(incomplete)).toEqual(["th: save", "zh: save"]);
});

it("reports texts that are wrong in any case", () => {
  expect(catalogProblems(incomplete)).toEqual([
    "th: rows: placeholders differ",
    "zh: old: not in English",
  ]);
});

it("fills in variables", () => {
  const catalog = { en: { rows: "{n} rows" }, th: { rows: "{n}" }, zh: { rows: "{n} 行" } };
  expect(translate(catalog, "zh", "rows", { n: 3 })).toBe("3 行");
});
