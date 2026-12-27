import { useCallback } from "react";

import { LANGS, useLanguage, type Lang } from "./language";

export type Vars = Record<string, string | number>;
/** English defines the keys; Thai and Chinese must have the same ones. */
export type Catalog<K extends string> = Record<Lang, Record<K, string>>;

export function translate<K extends string>(
  catalog: Catalog<K>,
  lang: Lang,
  key: K,
  vars: Vars = {},
): string {
  return catalog[lang][key].replace(/\{(\w+)\}/g, (match, name: string) =>
    name in vars ? String(vars[name]) : match,
  );
}

/** A `useT` hook for one catalog; components re-render when the language changes. */
export function createUseT<K extends string>(catalog: Catalog<K>) {
  return function useT() {
    const lang = useLanguage((s) => s.lang);
    return useCallback((key: K, vars?: Vars) => translate(catalog, lang, key, vars), [lang]);
  };
}

const placeholders = (text: string) => (text.match(/\{\w+\}/g) ?? []).sort().join();

/** What is wrong with a catalog, as "lang: key: problem"; every app tests its own. */
export function catalogProblems(catalog: Record<Lang, Record<string, string>>): string[] {
  const problems: string[] = [];
  for (const lang of LANGS) {
    for (const [key, english] of Object.entries(catalog.en)) {
      const text = catalog[lang][key];
      if (!text?.trim()) problems.push(`${lang}: ${key}: missing`);
      else if (placeholders(text) !== placeholders(english))
        problems.push(`${lang}: ${key}: placeholders differ`);
    }
    for (const key of Object.keys(catalog[lang]))
      if (!(key in catalog.en)) problems.push(`${lang}: ${key}: not in English`);
  }
  return problems;
}
