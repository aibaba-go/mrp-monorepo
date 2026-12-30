import { call, type components } from "@mrp/api-client";
import {
  DataList,
  known,
  ListFilters,
  PageHeader,
  SearchField,
  useListState,
  useMoment,
} from "@mrp/ui";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Select } from "antd";

import { DayFilter } from "../../components/DayFilter";
import { useT, type TextKey } from "../../i18n";
import { useCompany } from "../../layout/company";
import { permissionName, roleName } from "../identity";
import { CRM_LOG_FIELDS, INQUIRY_LOG_FIELDS, ORDER_LOG_FIELDS, QUOTATION_LOG_FIELDS } from "../crm";
import { STOCK_LOG_FIELDS } from "../inventory";
import { ITEM_FIELDS } from "../items";
import { PRODUCTION_LOG_FIELDS } from "../production/fields";
import { FEEDBACK_LOG_FIELDS } from "../feedback/fields";
import { SHIPMENT_LOG_FIELDS } from "../shipping/fields";
import { PURCHASE_LOG_FIELDS, TERM_FIELDS, VENDOR_FIELDS } from "../purchasing";
import { RECIPE_FIELDS } from "../recipes";

type Entry = components["schemas"]["LogEntry"];
type Kind = Entry["record_kind"];

const ACTIONS: Record<Entry["action"], TextKey> = {
  create: "log.create",
  update: "log.update",
  status: "log.status",
  delete: "log.delete",
  restore: "log.restore",
  sign_in: "log.sign_in",
  sign_out: "log.sign_out",
  password: "log.password",
  password_link: "log.password_link",
  visit: "log.visit",
  visit_end: "log.visit_end",
};
/** With the right that somebody needs to see entries of this kind. */
const KINDS: Record<Kind, { label: TextKey; needs: string }> = {
  item: { label: "log.kind.item", needs: "items:read" },
  item_group: { label: "log.kind.item_group", needs: "items:read" },
  unit: { label: "log.kind.unit", needs: "items:read" },
  customer: { label: "customer", needs: "customers:read" },
  inquiry: { label: "inquiry", needs: "inquiries:read" },
  quotation: { label: "quotation", needs: "quotations:read" },
  customer_order: { label: "order", needs: "customer_orders:read" },
  company_settings: { label: "companySettings", needs: "settings:read" },
  interaction: { label: "interactions", needs: "customers:read" },
  bom: { label: "log.kind.bom", needs: "boms:read" },
  routing: { label: "log.kind.routing", needs: "routings:read" },
  work_center: { label: "center", needs: "work_centers:read" },
  vendor: { label: "vendor", needs: "vendors:read" },
  exchange_rate: { label: "rates", needs: "costs:read" },
  purchase_order: { label: "purchase", needs: "purchase_orders:read" },
  manufacturing_order: { label: "production.order", needs: "manufacturing_orders:read" },
  shipment: { label: "shipment", needs: "shipments:read" },
  feedback: { label: "feedback", needs: "feedback:read" },
  purchase_term: { label: "log.kind.purchase_term", needs: "vendors:read" },
  member: { label: "log.kind.member", needs: "members:read" },
  invitation: { label: "log.kind.invitation", needs: "members:read" },
  location: { label: "location", needs: "stock:read" },
  lot: { label: "lot", needs: "stock:read" },
  write_off: { label: "log.kind.write_off", needs: "stock:read" },
  role: { label: "log.kind.role", needs: "roles:read" },
  account: { label: "log.kind.account", needs: "members:read" },
  company: { label: "log.kind.company", needs: "members:read" },
  number_series: { label: "log.kind.number_series", needs: "settings:read" },
};
const FIELDS: Record<string, TextKey> = {
  ...ITEM_FIELDS,
  ...VENDOR_FIELDS,
  ...TERM_FIELDS,
  ...RECIPE_FIELDS,
  ...CRM_LOG_FIELDS,
  name: "name",
  role: "role",
  status: "status",
  permissions: "permissions",
  password: "log.field.password",
  link: "log.field.link",
  last_action: "log.field.last_action",
  prefix: "numbers.prefix",
  width: "numbers.width",
  next_number: "numbers.next",
  conversions: "units.conversions",
  rate: "rates.rate",
};
/** Those that have another name in records of these kinds. */
const FIELDS_OF: Partial<Record<Kind, Record<string, TextKey>>> = {
  inquiry: INQUIRY_LOG_FIELDS,
  lot: STOCK_LOG_FIELDS,
  write_off: { ...STOCK_LOG_FIELDS, kind: "off.kind" },
  quotation: QUOTATION_LOG_FIELDS,
  customer_order: ORDER_LOG_FIELDS,
  purchase_order: PURCHASE_LOG_FIELDS,
  manufacturing_order: PRODUCTION_LOG_FIELDS,
  shipment: SHIPMENT_LOG_FIELDS,
  feedback: FEEDBACK_LOG_FIELDS,
  company_settings: {
    name_th: "companySettings.nameTh",
    name_en: "companySettings.nameEn",
    address_th: "companySettings.addressTh",
    address_en: "companySettings.addressEn",
    logo: "companySettings.logo",
    tax_rate: "companySettings.taxRate",
    quotation_days: "companySettings.quotationDays",
  },
};
function nameOf(t: ReturnType<typeof useT>, kind: Kind, field: string): string {
  const name = FIELDS_OF[kind]?.[field] ?? FIELDS[field];
  return name ? t(name) : field;
}
/** Fields whose values are codes, with the beginning of their texts. */
const CODES: Record<string, string> = {
  status: "status",
  source: "item.source",
  state: "item.state",
  payment_from: "vendor.paymentFrom",
  kind: "center.kind",
};
/** Those that mean something else in records of these kinds. */
const CODES_OF: Partial<Record<Kind, Record<string, string>>> = {
  customer: { status: "customer.status", language: "customer.language" },
  inquiry: { status: "inquiry.status" },
  quotation: { status: "quotation.status", language: "customer.language" },
  customer_order: { status: "order.status", language: "customer.language" },
  purchase_order: { status: "purchase.status" },
  manufacturing_order: { status: "production.status" },
  shipment: { status: "shipment.status" },
  feedback: {
    status: "feedback.status",
    kind: "feedback.kind",
    solution: "feedback.solution",
  },
  interaction: { kind: "interaction.kind" },
  lot: { status: "lot.state" },
  write_off: { kind: "off.kind", status: "off.status" },
};
const MOMENTS = ["last_action", "happened_at"];
const FILTERS = ["q", "actor", "action", "kind", "since", "until"] as const;

/** PG-IAM-08: who did what (FR-IAM-22). */
export function LogPage() {
  const t = useT();
  const { api, can, key } = useCompany();
  const state = useListState(FILTERS);
  const { page, filters, filter } = state;
  const moment = useMoment();
  const text = useValueText();
  const query = {
    ...filters,
    page,
    action: known(ACTIONS, filters.action),
    kind: known(KINDS, filters.kind),
  };
  const log = useQuery({
    queryKey: key("log", JSON.stringify(query)),
    queryFn: () => call(api.GET("/api/v1/action-log", { params: { query } })),
    placeholderData: keepPreviousData,
  });
  const people = useQuery({
    queryKey: key("log", "people"),
    queryFn: () => call(api.GET("/api/v1/action-log/people")),
  });
  const kinds = (Object.keys(KINDS) as Kind[]).filter((kind) => can(KINDS[kind].needs));

  return (
    <>
      <PageHeader title={t("log")} />
      <ListFilters state={state}>
        <SearchField label={t("log.search")} value={filters.q} onSearch={(q) => filter({ q })} />
        <Select
          allowClear
          showSearch
          optionFilterProp="label"
          aria-label={t("log.person")}
          placeholder={t("log.person")}
          value={filters.actor}
          onChange={(actor?: string) => filter({ actor })}
          options={[
            ...(people.data ?? []).map(({ id, name }) => ({ value: id, label: name })),
            { value: "operator", label: t("log.operator") },
          ]}
        />
        <Select
          allowClear
          aria-label={t("log.action")}
          placeholder={t("log.action")}
          value={filters.action}
          onChange={(action?: string) => filter({ action })}
          options={Object.entries(ACTIONS).map(([value, label]) => ({ value, label: t(label) }))}
        />
        <Select
          allowClear
          aria-label={t("log.kind")}
          placeholder={t("log.kind")}
          value={filters.kind}
          onChange={(kind?: string) => filter({ kind })}
          options={kinds.map((value) => ({ value, label: t(KINDS[value].label) }))}
        />
        {(["since", "until"] as const).map((name) => (
          <DayFilter
            key={name}
            label={t(`log.${name}`)}
            value={filters[name]}
            onChosen={(day) => filter({ [name]: day })}
          />
        ))}
      </ListFilters>
      <DataList<Entry>
        query={log}
        state={state}
        empty={t("log.empty")}
        columns={[
          { title: t("log.time"), render: (_, { at }) => moment(at) },
          {
            title: t("log.person"),
            render: (_, { actor_kind, actor_name }) =>
              actor_name ?? t(actor_kind === "operator" ? "log.operator" : "log.system"),
          },
          { title: t("log.action"), render: (_, { action }) => t(ACTIONS[action]) },
          {
            title: t("log.record"),
            render: (_, { record_kind, record_name }) =>
              !record_name
                ? t(KINDS[record_kind].label)
                : `${t(KINDS[record_kind].label)}: ${
                    record_kind === "number_series"
                      ? t(`numbers.${record_name}` as TextKey)
                      : text(record_kind, "name", record_name)
                  }`,
          },
          {
            title: t("log.changes"),
            render: (_, { record_kind, changes }) =>
              Object.entries(changes ?? {}).map(([field, change]) => (
                <div key={field}>
                  {nameOf(t, record_kind, field)}: {text(record_kind, field, change)}
                </div>
              )),
          },
          { title: t("log.ip"), render: (_, { ip }) => ip ?? "–" },
        ]}
      />
    </>
  );
}

/** Turns what the log has stored into words: codes of preset roles, states and permissions. */
function useValueText() {
  const t = useT();
  const moment = useMoment();
  const single = (kind: Kind, field: string, value: unknown): string => {
    if (typeof value === "boolean") return t(value ? "yes" : "no");
    if (typeof value !== "string") return value == null ? "–" : String(value);
    if (value.startsWith("preset:")) return roleName(t, { name: null, preset: value.slice(7) });
    if (MOMENTS.includes(field)) return moment(value);
    const codes = CODES_OF[kind]?.[field] ?? CODES[field];
    return codes ? t(`${codes}.${value}` as TextKey) : value;
  };
  return (kind: Kind, field: string, value: unknown): string => {
    if (value === null) return t("log.changed");
    if (!Array.isArray(value)) return single(kind, field, value);
    const [before, after] = value as [unknown, unknown];
    if (!Array.isArray(after))
      return before == null
        ? single(kind, field, after)
        : `${single(kind, field, before)} → ${single(kind, field, after)}`;
    const old = Array.isArray(before) ? (before as string[]) : [];
    const added = (after as string[]).filter((item) => !old.includes(item));
    const removed = old.filter((item) => !after.includes(item));
    const list = (sign: string, items: string[]) =>
      items.map((item) => `${sign} ${permissionName(t, item)}`);
    return [...list("+", added), ...list("−", removed)].join(", ") || "–";
  };
}
