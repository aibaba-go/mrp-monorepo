import { ApiError } from "@mrp/api-client";
import type { UseQueryResult } from "@tanstack/react-query";
import { Alert, Button, Result, Skeleton } from "antd";
import { useEffect, type ReactNode } from "react";
import { useRouteError } from "react-router";

import { useUiT } from "../i18n/messages";
import { useErrorText } from "./messages";

const isCode = (error: unknown, code: string) => error instanceof ApiError && error.code === code;

/** "Problem number …" for the support staff, when the server itself failed. */
function useProblemNumber(error: unknown): string | undefined {
  const t = useUiT();
  return error instanceof ApiError && error.status >= 500 && error.requestId
    ? t("problemNumber", { id: error.requestId })
    : undefined;
}

/** In place of a page or part of a page that could not be read. */
export function ErrorPanel(props: { error: unknown; retry?: () => void; busy?: boolean }) {
  const { error, retry, busy } = props;
  const t = useUiT();
  const text = useErrorText();
  const number = useProblemNumber(error);
  if (isCode(error, "forbidden")) return <NoPermission />;
  return (
    <div role="alert">
      <Result
        status="warning"
        title={text(error)}
        subTitle={number}
        extra={
          retry && (
            <Button type="primary" loading={busy} onClick={retry}>
              {t("retry")}
            </Button>
          )
        }
      />
    </div>
  );
}

/** For the router: a page that crashed, or whose code could not be loaded after a new version was
 * deployed. */
export function PageCrashed() {
  const t = useUiT();
  const error = useRouteError();
  useEffect(() => console.error(error), [error]);
  // offline, reloading would replace the application with an error page of the browser
  const reload = () => navigator.onLine && window.location.reload();
  return (
    <div role="alert">
      <Result
        status="warning"
        title={t("crashed")}
        subTitle={t("crashedHint")}
        extra={
          <Button type="primary" onClick={reload}>
            {t("retry")}
          </Button>
        }
      />
    </div>
  );
}

export function NoPermission() {
  const t = useUiT();
  return (
    <div role="alert">
      <Result status="info" title={t("noPermission")} subTitle={t("noPermissionHint")} />
    </div>
  );
}

/** Above the fields of a form or in a dialog; nothing without an error. */
export function ErrorAlert({ error }: { error: unknown }) {
  const text = useErrorText();
  const number = useProblemNumber(error);
  // the sign-in dialog says it already
  if (!error || isCode(error, "not_signed_in")) return null;
  return (
    <Alert
      role="alert"
      type="error"
      showIcon
      message={text(error)}
      description={number}
      style={{ marginBottom: 16 }}
    />
  );
}

export function Loading() {
  const t = useUiT();
  return (
    <div role="status" aria-label={t("loading")}>
      <Skeleton active />
    </div>
  );
}

/** What a page shows while its data loads, when that failed, and when it is there (FR-COM-20).
 * Data that was already shown stays when reading it again fails. */
export function QueryView<T>(props: {
  query: UseQueryResult<T, Error>;
  children: (data: T) => ReactNode;
}) {
  const { query, children } = props;
  if (query.data !== undefined) return <>{children(query.data)}</>;
  // An ended session is no failure of the page: it is read again after signing in.
  if (query.error && !isCode(query.error, "not_signed_in"))
    return (
      <ErrorPanel
        error={query.error}
        retry={() => void query.refetch()}
        busy={query.isFetching}
      />
    );
  return <Loading />;
}
