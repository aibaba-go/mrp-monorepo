import { createApiClient, type ApiClient, type components } from "@mrp/api-client";
import { createContext, useContext } from "react";

export type Me = components["schemas"]["Me"];
export type MyCompany = components["schemas"]["MyCompany"];

export interface CompanyAccess {
  company: MyCompany;
  /** Sends every request for this company. */
  api: ApiClient;
  /** Whether to show something. The backend decides again for each request. */
  can: (permission: string) => boolean;
  /** Query keys that never mix two companies. */
  key: (...parts: string[]) => string[];
  path: (page: string) => string;
}

export const CompanyContext = createContext<CompanyAccess | null>(null);

/** The company of the address; inside /c/<id> only. */
export function useCompany(): CompanyAccess {
  const access = useContext(CompanyContext);
  if (!access) throw new Error("useCompany outside of a company");
  return access;
}

export function accessTo(company: MyCompany): CompanyAccess {
  return {
    company,
    api: createApiClient({ companyId: company.id }),
    can: (permission) => company.permissions.includes(permission),
    key: (...parts) => ["company", company.id, ...parts],
    path: (page) => `/c/${company.id}${page}`,
  };
}

const LAST = "mrp.company";

export function rememberCompany(id: string) {
  try {
    localStorage.setItem(LAST, id);
  } catch {
    // storage blocked: the list keeps its order
  }
}

/** The company used last in this browser comes first (FR-COM-17). */
export function lastFirst(companies: MyCompany[]): MyCompany[] {
  let last: string | null = null;
  try {
    last = localStorage.getItem(LAST);
  } catch {
    // storage blocked
  }
  return [...companies].sort((a, b) => Number(b.id === last) - Number(a.id === last));
}
