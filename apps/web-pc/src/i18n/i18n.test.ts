import { catalogProblems } from "@mrp/ui";

import { catalog } from ".";

it("AC-PLAT-14 every text has Thai, English and Chinese", () => {
  expect(catalogProblems(catalog)).toEqual([]);
});
