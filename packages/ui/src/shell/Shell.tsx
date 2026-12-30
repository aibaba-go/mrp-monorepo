import { Button, Dropdown, Layout, Menu, type MenuProps } from "antd";
import { useState, type ReactNode } from "react";
import { Link, useLocation, useNavigate } from "react-router";

import { LanguageSwitch } from "../components/LanguageSwitch";
import type { Lang } from "../i18n/language";
import { useUiT } from "../i18n/messages";
import { SIGN_OUT } from "../session/Session";
import { Icon, type IconName } from "./Icon";
import { openWithKeyboard } from "./openWithKeyboard";
import "./Shell.css";

export interface MenuEntry {
  path: string;
  label: string;
  icon: IconName;
  /** Other pages that belong to it. */
  also?: string[];
  /** Heading above this and the following entries of the same group. */
  group?: string;
}

export interface ShellProps {
  /** Only what the person may open. */
  menu: MenuEntry[];
  /** Left in the top bar: the company, or the name of the application. */
  place: ReactNode;
  person: string;
  personMenu?: { path: string; label: string }[];
  onLanguage?: (lang: Lang) => void;
  /** Above every page, for somebody who is only a guest here; `leave` then replaces "Sign out". */
  guest?: { notice: string; leave: string };
  children: ReactNode;
}

const KEY = "mrp.menu";

function useCollapsed() {
  const [collapsed, setCollapsed] = useState(() => {
    try {
      return localStorage.getItem(KEY) === "collapsed";
    } catch {
      return false; // storage blocked
    }
  });
  const toggle = () => {
    setCollapsed(!collapsed);
    try {
      localStorage.setItem(KEY, collapsed ? "open" : "collapsed");
    } catch {
      // storage blocked: for this visit only
    }
  };
  return [collapsed, toggle] as const;
}

/** The entry of the page at `pathname`: the longest path that leads to it. */
export function currentEntry(menu: MenuEntry[], pathname: string): string | undefined {
  return menu
    .flatMap(({ path, also = [] }) => [path, ...also].map((page) => ({ path, page })))
    .filter(({ page }) => pathname === page || pathname.startsWith(`${page}/`))
    .sort((a, b) => b.page.length - a.page.length)[0]?.path;
}

/** The frame of both applications: menu on the left, top bar, page (PG-COM-02). */
export function Shell(props: ShellProps) {
  const { menu, place, person, personMenu = [], onLanguage, guest, children } = props;
  const t = useUiT();
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const [collapsed, toggle] = useCollapsed();
  const active = currentEntry(menu, pathname);

  const items: NonNullable<MenuProps["items"]> = [];
  let group: string | undefined;
  for (const entry of menu) {
    if (entry.group && entry.group !== group && !collapsed)
      items.push({ type: "group", key: entry.group, label: entry.group });
    group = entry.group;
    items.push({
      key: entry.path,
      icon: <Icon name={entry.icon} />,
      label: <Link to={entry.path}>{entry.label}</Link>,
    });
  }
  const personItems: MenuProps["items"] = [
    ...personMenu.map(({ path, label }) => ({ key: path, label: <Link to={path}>{label}</Link> })),
    {
      key: "/sign-out",
      label: (
        <Link to="/sign-out" state={SIGN_OUT}>
          {guest?.leave ?? t("signOut")}
        </Link>
      ),
    },
  ];
  return (
    <Layout className="shell" hasSider>
      <a className="shell__skip" href="#page">
        {t("skip")}
      </a>
      <Layout.Sider
        theme="light"
        width={232}
        collapsedWidth={64}
        collapsed={collapsed}
        className="shell__side"
      >
        <div className="shell__brand">MRP</div>
        <nav aria-label={t("menu")}>
          <Menu
            mode="inline"
            inlineCollapsed={collapsed}
            items={items}
            onClick={openWithKeyboard(navigate)}
            selectedKeys={active ? [active] : []}
          />
        </nav>
      </Layout.Sider>
      <Layout>
        {guest && (
          <div className="shell__guest" role="note">
            <span>{guest.notice}</span>
            <Link to="/sign-out" state={SIGN_OUT}>
              {guest.leave}
            </Link>
          </div>
        )}
        <Layout.Header className="shell__bar">
          <Button
            type="text"
            aria-label={collapsed ? t("menu.open") : t("menu.close")}
            aria-expanded={!collapsed}
            icon={<Icon name="menu" />}
            onClick={toggle}
          />
          <div className="shell__place">{place}</div>
          <LanguageSwitch onChosen={onLanguage} />
          <Dropdown
            autoFocus // on the entries, for the keyboard
            trigger={["click"]}
            menu={{
              items: personItems,
              onClick: openWithKeyboard(navigate, (path) =>
                path === "/sign-out" ? SIGN_OUT : undefined,
              ),
            }}
          >
            <Button type="text">
              <Icon name="person" />
              <span className="shell__name">{person}</span>
              <Icon name="down" size={14} />
            </Button>
          </Dropdown>
        </Layout.Header>
        <Layout.Content id="page" tabIndex={-1} className="shell__page">
          {children}
        </Layout.Content>
      </Layout>
    </Layout>
  );
}

/** Title and actions of a page inside the frame; `tag` is a state of the record. */
export function PageHeader(props: { title: string; tag?: ReactNode; actions?: ReactNode }) {
  const { title, tag, actions } = props;
  return (
    <div className="page-header">
      <div className="page-header__name">
        <h1 className="page-header__title">{title}</h1>
        {tag}
      </div>
      {actions}
    </div>
  );
}
