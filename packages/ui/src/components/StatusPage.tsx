import type { BackendStatus } from "@mrp/api-client";
import { useQuery } from "@tanstack/react-query";
import { Button, Card, Result, Typography } from "antd";

import { useUiT } from "../i18n/messages";
import { LanguageSwitch } from "./LanguageSwitch";
import "./StatusPage.css";

const ICONS = { ok: "success", unavailable: "warning", unreachable: "error" } as const;

export interface StatusPageProps {
  title: string;
  fetchStatus: () => Promise<BackendStatus>;
}

/** The first page of both applications until login exists: is the system up? (FR-PLAT-06) */
export function StatusPage({ title, fetchStatus }: StatusPageProps) {
  const t = useUiT();
  const { data, isFetching, refetch } = useQuery({
    queryKey: ["backend-status"],
    queryFn: fetchStatus,
  });
  return (
    <div className="status-page">
      <header className="status-page__header">
        <Typography.Title level={1} className="status-page__title">
          {title}
        </Typography.Title>
        <LanguageSwitch />
      </header>
      <main className="status-page__main">
        <Card className="status-page__card">
          <div role="status">
            {!data ? (
              <Result status="info" title={t("status.checking")} />
            ) : (
              <Result
                status={ICONS[data.state]}
                title={t(`status.${data.state}`)}
                subTitle={
                  <>
                    {data.state !== "ok" && <div>{t(`status.${data.state}Hint`)}</div>}
                    {"version" in data && (
                      <div>{t("status.version", { version: data.version })}</div>
                    )}
                  </>
                }
                extra={
                  data.state !== "ok" && (
                    <Button type="primary" loading={isFetching} onClick={() => void refetch()}>
                      {t("retry")}
                    </Button>
                  )
                }
              />
            )}
          </div>
        </Card>
      </main>
    </div>
  );
}
