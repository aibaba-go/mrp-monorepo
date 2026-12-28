import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { App, ConfigProvider } from "antd";
import enUS from "antd/locale/en_US";
import thTH from "antd/locale/th_TH";
import zhCN from "antd/locale/zh_CN";
import { useEffect, useState, type ReactNode } from "react";

import { loadChineseFont } from "../fonts";
import { useLanguage } from "../i18n/language";
import { theme as base } from "../theme";

// People who switched animations off in their system get none here either.
const motion = !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const theme = { ...base, token: { ...base.token, motion } };

const LOCALES = { th: thTH, en: enUS, zh: zhCN };

/** Language, theme and server data for a whole application. */
export function AppProviders({ children }: { children: ReactNode }) {
  const lang = useLanguage((s) => s.lang);
  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          // No request without a person behind it: it would keep the session alive (plan W3).
          queries: {
            retry: false,
            refetchOnWindowFocus: false,
            refetchOnReconnect: false,
            networkMode: "always", // without a connection fail and say so, do not wait
          },
        },
      }),
  );
  useEffect(() => {
    document.documentElement.lang = lang;
    // the system font stays if the font cannot be loaded
    if (lang === "zh") loadChineseFont().catch(() => {});
  }, [lang]);
  return (
    <ConfigProvider locale={LOCALES[lang]} theme={theme} button={{ autoInsertSpace: false }}>
      <App>
        <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
      </App>
    </ConfigProvider>
  );
}
