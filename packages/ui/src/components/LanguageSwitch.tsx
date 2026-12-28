import { Select } from "antd";

import { useLanguage, type Lang } from "../i18n/language";
import { useUiT } from "../i18n/messages";

// Each language in its own script, so that people find theirs in any interface language.
const NAMES: { value: Lang; label: string }[] = [
  { value: "th", label: "ไทย" },
  { value: "en", label: "English" },
  { value: "zh", label: "中文" },
];

/** `onChosen`: what else a choice does, e.g. saving it in the account. */
export function LanguageSwitch({ onChosen }: { onChosen?: (lang: Lang) => void }) {
  const t = useUiT();
  const { lang, setLang } = useLanguage();
  return (
    <Select<Lang>
      aria-label={t("language")}
      value={lang}
      onChange={(chosen) => {
        setLang(chosen);
        onChosen?.(chosen);
      }}
      options={NAMES}
      style={{ width: 112 }}
    />
  );
}
