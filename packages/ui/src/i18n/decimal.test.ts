import { expect, it } from "vitest";

import { formatDecimal } from "./decimal";

it.each([
  ["70", 0, "70"],
  ["70", 2, "70.00"],
  ["70.5", 2, "70.50"],
  ["70.1234", 2, "70.1234"],
  ["1234567890.1234", 2, "1,234,567,890.1234"],
  ["999", 0, "999"],
  ["0.0001", 0, "0.0001"],
])("BR-GEN-001 shows %s with at least %i decimals as %s", (text, minimum, shown) => {
  expect(formatDecimal(text, minimum)).toBe(shown);
});
