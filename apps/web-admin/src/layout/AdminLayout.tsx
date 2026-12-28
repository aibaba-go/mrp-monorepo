import { call, type components } from "@mrp/api-client";
import { Session, Shell, useMe } from "@mrp/ui";
import { Result, Typography } from "antd";
import { Link, Outlet } from "react-router";

import { OperatorSignInForm } from "../features/platform";
import { useT } from "../i18n";
import { api } from "../services";

type Operator = components["schemas"]["OperatorMe"];

const fetchMe = () => call(api.GET("/api/v1/admin/me"));

/** The frame for everything that needs a signed-in operator. */
export function AdminLayout() {
  return (
    <Session<Operator>
      fetchMe={fetchMe}
      idOf={(me) => me.username}
      signInForm={(done) => <OperatorSignInForm done={done} />}
    >
      <Frame />
    </Session>
  );
}

function Frame() {
  const t = useT();
  const me = useMe<Operator>();
  return (
    <Shell
      menu={[
        { path: "/", label: t("companies"), icon: "company" },
        { path: "/password-reset", label: t("reset"), icon: "key" },
      ]}
      place={<Typography.Text strong>{t("title")}</Typography.Text>}
      person={me.username}
    >
      <Outlet />
    </Shell>
  );
}

export function NotFoundPage() {
  const t = useT();
  return (
    <Result
      status="info"
      title={t("notFound")}
      extra={<Link to="/">{t("companies")}</Link>}
    />
  );
}
