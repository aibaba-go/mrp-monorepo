// Until a company can choose its time zone and format: Thailand, and 2026-12-31 14:05. Not the
// format of the browser, which would show the Buddhist year in Thai.
const OPTIONS = { timeZone: "Asia/Bangkok", dateStyle: "short" } as const;
const DAY = new Intl.DateTimeFormat("sv-SE", OPTIONS);
const MOMENT = new Intl.DateTimeFormat("sv-SE", { ...OPTIONS, timeStyle: "short" });

export const formatDay = (at: string) => DAY.format(new Date(at));
export const formatMoment = (at: string) => MOMENT.format(new Date(at));

/** A hook already now, because the format will come from the settings of the company. */
export const useMoment = () => formatMoment;
export const useDay = () => formatDay;
