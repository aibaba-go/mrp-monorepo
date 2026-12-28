import { createUseT, type Catalog } from "@mrp/ui";

const en = {
  cannotOpen: "This company cannot be opened",
  cannotOpenHint: "It does not exist, it is closed, or you are not a member of it.",
  chooseCompany: "Choose a company",
  companies: "Companies",
  email: "Email",
  home: "Home",
  "home.hello": "Hello, {name}",
  "home.nothing": "Your role opens no pages yet. Ask an administrator of your company.",
  "home.role": "{role} at {company}",
  languageNotSaved: "The language is changed here, but could not be saved in your account.",
  members: "Members",
  name: "Name",
  noCompany: "There is no company you can open",
  noCompanyHint: "Ask the administrator of your company to invite you or to activate you again.",
  notFound: "This page does not exist",
  role: "Role",
  "role.administrator": "Administrator",
  "role.engineering": "Engineering",
  "role.manager": "Manager",
  "role.planning": "Planning",
  "role.purchasing": "Purchasing",
  "role.sales": "Sales",
  "role.viewer": "Viewer",
  "role.warehouse": "Warehouse",
  settings: "Settings",
  "signIn.title": "Sign in",
  status: "Status",
  "status.active": "Active",
  "status.inactive": "Deactivated",
  "statusPage.title": "MRP",
  switchCompany: "{name}, switch company",
  toStart: "To the start page",
};

export type TextKey = keyof typeof en;

/** Thai and Chinese follow later; until then English is shown (FR-PLAT-06). */
export const catalog: Catalog<TextKey> = { en, th: {}, zh: {} };

export const useT = createUseT(catalog);
