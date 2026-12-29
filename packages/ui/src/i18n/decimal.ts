/** "1234.5" as 1,234.5; `minimum` decimals at least, for prices (BR-GEN-001). Works on the text, as
 * a number would lose digits. */
export function formatDecimal(text: string, minimum = 0): string {
  const [whole = "", part = ""] = text.split(".");
  const decimals = part.padEnd(minimum, "0");
  return whole.replace(/\B(?=(\d{3})+$)/g, ",") + (decimals && `.${decimals}`);
}

/** A hook already now, because the format will come from the settings of the company. */
export const useDecimal = () => formatDecimal;
