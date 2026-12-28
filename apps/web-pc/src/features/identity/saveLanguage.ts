import { call } from "@mrp/api-client";
import type { Lang } from "@mrp/ui";
import { App } from "antd";

import { useT } from "../../i18n";
import { api } from "../../services";

/** Keeps a chosen language in the account (FR-COM-21); the page has changed already. */
export function useSaveLanguage() {
  const t = useT();
  const { message } = App.useApp();
  return (locale: Lang) => {
    call(api.PATCH("/api/v1/me", { body: { locale } })).catch(
      () => void message.warning(t("languageNotSaved")),
    );
  };
}
