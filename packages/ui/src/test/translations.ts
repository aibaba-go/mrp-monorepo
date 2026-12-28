/// <reference types="node" />
import { expect } from "vitest";

import { catalogProblems, missingTranslations, type Catalog } from "../i18n/catalog";

/** Thai and Chinese may follow later; `REQUIRE_TRANSLATIONS=1 pnpm test` lists what is missing. */
export function checkCatalog(catalog: Catalog<string>) {
  expect(catalogProblems(catalog)).toEqual([]);
  if (process.env.REQUIRE_TRANSLATIONS) expect(missingTranslations(catalog)).toEqual([]);
}
