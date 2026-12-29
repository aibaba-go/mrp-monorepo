// Several quantities in one field: "100, 200, 500".

export const MOST_QUANTITIES = 5;
const NUMBER = /^(?=.*[1-9])[0-9]{1,14}(\.[0-9]{1,4})?$/;
const DECIMAL = /^[0-9]{1,14}(\.[0-9]{1,4})?$/;
export const isDecimal = (text?: string) => DECIMAL.test((text ?? "").trim());
/** 0 to `most`, with at most 2 decimals. */
export const isPercent = (text?: string, most = 100) =>
  /^[0-9]{1,4}(\.[0-9]{1,2})?$/.test((text ?? "").trim()) && Number(text) <= most;
/** As the server writes numbers: 10, not 010 or 10.0. What is no number stays as it is. */
export function plainNumber(typed: string): string {
  const text = typed.trim();
  if (!/^[0-9]+(\.[0-9]+)?$/.test(text)) return text;
  const whole = text.replace(/^0+(?=\d)/, "");
  return whole.includes(".") ? whole.replace(/\.?0+$/, "") : whole;
}

const all = (text = "") =>
  text
    // 1,500 is one number, which is refused, and not 1 and 500
    .split(/[\s;]+|,(?=\s|$)/)
    .filter(Boolean)
    .map(plainNumber);

/** Each once, in the order in which they were typed. */
export const splitQuantities = (text?: string) => [...new Set(all(text))];
/** One of them is there twice, which may be a slip: 100, 100 for 100, 1000. */
export const isRepeated = (text?: string) => all(text).length > splitQuantities(text).length;

export function areQuantities(text?: string): boolean {
  const wanted = splitQuantities(text);
  return (
    wanted.length > 0 && wanted.length <= MOST_QUANTITIES && wanted.every((one) => NUMBER.test(one))
  );
}
