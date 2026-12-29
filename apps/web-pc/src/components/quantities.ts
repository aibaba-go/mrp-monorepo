// Several quantities in one field: "100, 200, 500".

export const MOST_QUANTITIES = 5;
const NUMBER = /^(?=.*[1-9])[0-9]{1,14}(\.[0-9]{1,4})?$/;
/** As the server writes numbers: 10, not 010 or 10.0. */
const plain = (text: string) =>
  NUMBER.test(text)
    ? text.replace(/^0+(?=\d)/, "").replace(/(\.\d*?)0+$/, "$1").replace(/\.$/, "")
    : text;

const all = (text = "") =>
  text
    // 1,500 is one number, which is refused, and not 1 and 500
    .split(/[\s;]+|,(?=\s|$)/)
    .filter(Boolean)
    .map(plain);

/** Each once, in the order in which they were typed. */
export const splitQuantities = (text?: string) => [...new Set(all(text))];
/** One of them is there twice, which may be a slip: 100, 100 for 100, 1000. */
export const isRepeated = (text?: string) => all(text).length > splitQuantities(text).length;

export function areQuantities(text?: string): boolean {
  const wanted = splitQuantities(text);
  return (
    wanted.length > 0 &&
    wanted.length <= MOST_QUANTITIES &&
    wanted.every((one) => NUMBER.test(one))
  );
}
