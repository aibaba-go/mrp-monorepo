import { call } from "@mrp/api-client";
import {
  NoPermission,
  openWithKeyboard,
  Session,
  Shell,
  useLanguage,
  useMe,
  type MenuEntry,
} from "@mrp/ui";
import { Button, Card, Dropdown, Result, Typography } from "antd";
import { useEffect, useMemo, type ReactNode } from "react";
import { Link, Navigate, Outlet, useNavigate, useParams } from "react-router";

import { roleName, UserSignInForm, useSaveLanguage } from "../features/identity";
import { VisitEnded } from "../features/visit";
import { useT } from "../i18n";
import { api } from "../services";
import {
  accessTo,
  CompanyContext,
  lastFirst,
  rememberCompany,
  useCompany,
  type Me,
} from "./company";
import { useMenu } from "./menu";
import "./OfficeLayout.css";

const fetchMe = () => call(api.GET("/api/v1/me"));

/** From signing in on, the language of the account counts (FR-COM-21). */
const adoptLanguage = (me: Me) => {
  if (!me.visiting) useLanguage.getState().setLang(me.locale);
};
/** An operator who enters another company starts afresh, like another person. */
const identity = (me: Me) => (me.visiting ? `${me.id} in ${me.companies[0]?.id}` : me.id);

function SignInAgain({ done }: { done: () => Promise<void> }) {
  return useMe<Me>().visiting ? <VisitEnded /> : <UserSignInForm done={done} />;
}

export function SignedIn() {
  return (
    <Session<Me>
      fetchMe={fetchMe}
      idOf={identity}
      onArrive={adoptLanguage}
      signInForm={(done) => <SignInAgain done={done} />}
    >
      <Outlet />
    </Session>
  );
}

function Frame(props: { menu: MenuEntry[]; place?: ReactNode; children: ReactNode }) {
  const t = useT();
  const me = useMe<Me>();
  const saveLanguage = useSaveLanguage();
  return (
    <Shell
      menu={props.menu}
      place={props.place}
      person={me.name}
      personMenu={me.visiting ? [] : [{ path: "/account", label: t("account") }]}
      onLanguage={me.visiting ? undefined : saveLanguage}
      guest={
        me.visiting
          ? {
              notice: t("visit.notice", { company: me.companies[0]?.name ?? "" }),
              leave: t("visit.leave"),
            }
          : undefined
      }
    >
      {props.children}
    </Shell>
  );
}

/** For pages of the person, which belong to no company. */
export function PersonLayout() {
  const t = useT();
  return (
    <Frame menu={[{ path: "/", label: t("companies"), icon: "company" }]}>
      <Outlet />
    </Frame>
  );
}

/** `/`: straight into the only company, or the list to choose from. */
export function CompaniesPage() {
  const t = useT();
  const { companies } = useMe<Me>();
  if (companies.length === 1) return <Navigate replace to={`/c/${companies[0]!.id}`} />;
  if (companies.length === 0)
    return <Result status="info" title={t("noCompany")} subTitle={t("noCompanyHint")} />;
  return (
    <>
      <h1 className="page-header__title">{t("chooseCompany")}</h1>
      <div className="companies">
        {lastFirst(companies).map((company) => (
          <Link key={company.id} to={`/c/${company.id}`}>
            <Card hoverable>
              <Card.Meta title={company.name} description={roleName(t, company.role)} />
            </Card>
          </Link>
        ))}
      </div>
    </>
  );
}

/** `/c/<id>/…`: the company of the address, if this person may enter it. */
export function CompanyLayout() {
  const t = useT();
  const { companyId } = useParams();
  const { companies } = useMe<Me>();
  const company = companies.find(({ id }) => id === companyId);
  const access = useMemo(() => company && accessTo(company), [company]);
  useEffect(() => {
    if (company) rememberCompany(company.id);
  }, [company]);
  // the same for a company of others and one that does not exist (AC-COM-19)
  if (!access)
    return (
      <Frame menu={[]}>
        <NotHere title={t("cannotOpen")} hint={t("cannotOpenHint")} />
      </Frame>
    );
  return (
    // the key: a page never keeps its state from one company to the next
    <CompanyContext.Provider key={access.company.id} value={access}>
      <CompanyFrame />
    </CompanyContext.Provider>
  );
}

function CompanyFrame() {
  return (
    <Frame menu={useMenu()} place={<CompanySwitch />}>
      <Outlet />
    </Frame>
  );
}

function CompanySwitch() {
  const t = useT();
  const { companies } = useMe<Me>();
  const { company } = useCompany();
  const navigate = useNavigate();
  if (companies.length < 2) return <Typography.Text strong>{company.name}</Typography.Text>;
  const items = lastFirst(companies).map(({ id, name }) => ({
    key: `/c/${id}`,
    label: <Link to={`/c/${id}`}>{name}</Link>,
  }));
  return (
    <Dropdown
      autoFocus // on the entries, for the keyboard
      trigger={["click"]}
      menu={{ items, selectedKeys: [`/c/${company.id}`], onClick: openWithKeyboard(navigate) }}
    >
      <Button type="text" aria-label={t("switchCompany", { name: company.name })}>
        <strong>{company.name}</strong> ▾
      </Button>
    </Dropdown>
  );
}

function NotHere({ title, hint }: { title: string; hint?: string }) {
  const t = useT();
  return (
    <Result
      status="info"
      title={title}
      subTitle={hint}
      extra={<Link to="/">{t("toStart")}</Link>}
    />
  );
}

export function NotFoundPage() {
  const t = useT();
  return <NotHere title={t("notFound")} />;
}

/** A page about the own account, which a visiting operator does not have here (AC-ADM-23). */
export function OwnAccount({ children }: { children: ReactNode }) {
  return useMe<Me>().visiting ? <NotFoundPage /> : children;
}

/** A page that needs a permission; says so when its address is opened without it. */
export function Allowed({ permission, children }: { permission: string; children: ReactNode }) {
  return useCompany().can(permission) ? children : <NoPermission />;
}
