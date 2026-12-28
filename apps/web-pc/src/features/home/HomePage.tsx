import { useMe } from "@mrp/ui";
import { Card, Typography } from "antd";
import { Link } from "react-router";

import { useT } from "../../i18n";
import { useCompany, type Me } from "../../layout/company";
import { useMenu } from "../../layout/menu";
import { roleName } from "../identity";
import "./HomePage.css";

/** PG-COM-01: the pages this person may open. */
export function HomePage() {
  const t = useT();
  const me = useMe<Me>();
  const { company } = useCompany();
  const pages = useMenu().slice(1);
  return (
    <>
      <h1 className="page-header__title">{t("home.hello", { name: me.name })}</h1>
      <Typography.Paragraph type="secondary">
        {t("home.role", { role: roleName(t, company.role), company: company.name })}
      </Typography.Paragraph>
      {pages.length === 0 && <Typography.Paragraph>{t("home.nothing")}</Typography.Paragraph>}
      <div className="home-tiles">
        {pages.map((page) => (
          <Link key={page.path} to={page.path}>
            <Card hoverable>{page.label}</Card>
          </Link>
        ))}
      </div>
    </>
  );
}
