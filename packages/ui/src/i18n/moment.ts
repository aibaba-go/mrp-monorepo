// Until a company can choose its time zone and format: Thailand, and 2026-12-31 14:05. Not the
// format of the browser, which would show the Buddhist year in Thai.
const OPTIONS = { timeZone: "Asia/Bangkok", dateStyle: "short" } as const;
const DAY = new Intl.DateTimeFormat("sv-SE", OPTIONS);
const MOMENT = new Intl.DateTimeFormat("sv-SE", { ...OPTIONS, timeStyle: "short" });

export const formatDay = (at: string) => DAY.format(new Date(at));
export const formatMoment = (at: string) => MOMENT.format(new Date(at));

// ---- for `<input type="date">` and `<input type="datetime-local">`

const OFFSET = "+07:00"; // of the time zone above
export const momentField = (at: string) => formatMoment(at).replace(" ", "T");
export const fromMomentField = (local: string) => `${local.slice(0, 16)}:00${OFFSET}`;

/** "2026-12-30", so many days or months from today */
export function dayFromToday(days = 0, months = 0): string {
  const [year, month, day] = DAY.format(new Date()).split("-").map(Number);
  // the 31st of a shorter month is its last day
  const last = new Date(Date.UTC(year!, month! + months, 0)).getUTCDate();
  const wanted = Date.UTC(year!, month! - 1 + months, Math.min(day!, months ? last : day!) + days);
  return new Date(wanted).toISOString().slice(0, 10);
}

/** A hook already now, because the format will come from the settings of the company. */
export const useMoment = () => formatMoment;
export const useDay = () => formatDay;
