import { create, type StoreApi, type UseBoundStore } from "zustand";

/** Interface languages (FR-PLAT-06). */
export const LANGS = ["th", "en", "zh"] as const;
export type Lang = (typeof LANGS)[number];

const KEY = "mrp.lang";

const isLang = (value: unknown): value is Lang => LANGS.includes(value as Lang);

/** "th-TH" → th, "zh-CN" → zh; any other language → en. */
export function fromBrowser(tag: string | undefined): Lang {
  const base = tag?.toLowerCase().split("-")[0];
  return isLang(base) ? base : "en";
}

function initial(): Lang {
  try {
    const stored = localStorage.getItem(KEY);
    if (isLang(stored)) return stored;
  } catch {
    // storage blocked: fall through to the browser language
  }
  return fromBrowser(navigator.language);
}

interface LanguageState {
  lang: Lang;
  setLang(lang: Lang): void;
}

export function createLanguageStore(): UseBoundStore<StoreApi<LanguageState>> {
  return create<LanguageState>((set) => ({
    lang: initial(),
    setLang(lang) {
      try {
        localStorage.setItem(KEY, lang);
      } catch {
        // storage blocked: the choice lasts for this visit only
      }
      set({ lang });
    },
  }));
}

export const useLanguage = createLanguageStore();
