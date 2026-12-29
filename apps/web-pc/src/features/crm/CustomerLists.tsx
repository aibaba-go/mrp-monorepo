import { call, type components } from "@mrp/api-client";
import {
  DataList,
  dayFromToday,
  ErrorAlert,
  known,
  ListFilters,
  PageHeader,
  SearchField,
  StatusTag,
  useDialog,
  useListState,
  useMoment,
  useSubmit,
} from "@mrp/ui";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, Select, Space, Typography } from "antd";
import { Link, useNavigate } from "react-router";

import { ImportButton } from "../../components/ImportButton";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import "./crm.css";
import { STATUSES, type Customer, type CustomerInList } from "./fields";
import { InteractionDialog } from "./InteractionDialog";
import { readCustomer, useManagers } from "./queries";

const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
const sorted = (sort: string | undefined, by: string[]) =>
  by.includes(sort?.replace(/^-/, "") ?? "") ? sort : undefined;

function Phone({ number }: { number?: string | null }) {
  return number ? <a href={`tel:${number.replace(/[^+0-9]/g, "")}`}>{number}</a> : "–";
}
function Mail({ address }: { address?: string | null }) {
  return address ? <a href={`mailto:${address}`}>{address}</a> : "–";
}
function NextContact({ customer }: { customer: CustomerInList }) {
  const day = customer.next_contact_on;
  if (!day) return "–";
  const late = day < dayFromToday();
  return late ? <Typography.Text type="danger">{day}</Typography.Text> : day;
}

const FILTERS = ["q", "status", "manager", "state"] as const;

/** PG-CRM-01 (FR-CRM-12). */
export function CustomersPage() {
  const t = useT();
  const { api, can, key, path } = useCompany();
  const navigate = useNavigate();
  const managers = useManagers();
  const state = useListState(FILTERS);
  const { filters, filter } = state;
  const manager_id = UUID.test(filters.manager ?? "") ? filters.manager : undefined;
  const query = {
    page: state.page,
    q: filters.q,
    sort: sorted(state.sort, ["code", "name", "next_contact_on"]),
    status: known(STATUSES, filters.status),
    manager_id,
    deleted: filters.state === "deleted" || undefined,
  };
  const customers = useQuery({
    queryKey: key("customers", "list", JSON.stringify(query)),
    queryFn: () => call(api.GET("/api/v1/customers", { params: { query } })),
    placeholderData: keepPreviousData,
  });
  return (
    <>
      <PageHeader
        title={t("customers")}
        actions={
          <Space wrap>
            <ImportButton kind="customers" />
            {can("customers:create") && (
              <Button type="primary" onClick={() => void navigate(path("/customers/new"))}>
                {t("customer.new")}
              </Button>
            )}
          </Space>
        }
      />
      <ListFilters state={state}>
        <SearchField
          label={t("vendors.search")}
          value={filters.q}
          onSearch={(q) => filter({ q })}
        />
        <Select
          allowClear
          aria-label={t("customer.status")}
          placeholder={t("customer.status")}
          value={query.status}
          onChange={(status?: string) => filter({ status })}
          options={Object.entries(STATUSES).map(([value, text]) => ({
            value,
            label: t(text),
          }))}
        />
        <Select
          allowClear
          showSearch
          optionFilterProp="label"
          aria-label={t("customer.manager")}
          placeholder={t("customer.manager")}
          value={manager_id}
          onChange={(manager?: string) => filter({ manager })}
          options={(managers.data ?? []).map(({ id, name }) => ({
            value: id,
            label: name,
          }))}
        />
        <Select
          allowClear
          aria-label={t("item.state")}
          placeholder={t("item.state")}
          value={query.deleted && "deleted"}
          onChange={(value?: string) => filter({ state: value })}
          options={[{ value: "deleted", label: t("customer.state.deleted") }]}
        />
      </ListFilters>
      <DataList<CustomerInList>
        query={customers}
        state={state}
        empty={t("customers.empty")}
        columns={[
          {
            key: "code",
            title: t("vendor.code"),
            dataIndex: "code",
            sorter: true,
          },
          {
            key: "name",
            title: t("vendor.name"),
            sorter: true,
            render: (_, customer) => (
              <Space size={8} wrap>
                <Link to={path(`/customers/${customer.id}`)}>{customer.name}</Link>
                {customer.other_name}
                {customer.deleted && (
                  <StatusTag tone="neutral">{t("customer.state.deleted")}</StatusTag>
                )}
              </Space>
            ),
          },
          {
            title: t("customer.status"),
            render: (_, { status }) => t(STATUSES[status]),
          },
          {
            title: t("vendor.phone"),
            render: (_, { phone }) => <Phone number={phone} />,
          },
          {
            title: t("email"),
            render: (_, { email }) => <Mail address={email} />,
          },
          {
            title: t("customer.manager"),
            render: (_, c) => c.manager_name ?? "–",
          },
          {
            key: "next_contact_on",
            title: t("customer.nextContact"),
            sorter: true,
            render: (_, customer) => <NextContact customer={customer} />,
          },
        ]}
      />
    </>
  );
}

const TODAY_FILTERS = ["who"] as const;

/** PG-CRM-03: whom to contact today (FR-CRM-03). */
export function TodayPage() {
  const t = useT();
  const { api, can, key, path } = useCompany();
  const moment = useMoment();
  const queryClient = useQueryClient();
  const state = useListState(TODAY_FILTERS);
  const { dialog, open, close } = useDialog<Customer>();
  const everybody = state.filters.who === "everybody";
  const query = {
    ...{ due: true, mine: !everybody, page: state.page },
    sort: sorted(state.sort, ["name", "next_contact_on"]) ?? "next_contact_on",
  };
  const customers = useQuery({
    queryKey: key("customers", "list", JSON.stringify(query)),
    queryFn: () => call(api.GET("/api/v1/customers", { params: { query } })),
    placeholderData: keepPreviousData,
  });
  const begin = useSubmit(async (id: string) => open(await readCustomer(api, id)));
  return (
    <>
      <PageHeader title={t("today")} />
      <ListFilters state={{ ...state, filtered: false }}>
        <Select
          aria-label={t("today.who")}
          value={everybody ? "everybody" : "mine"}
          onChange={(who: string) => state.filter({ who: who === "mine" ? undefined : who })}
          options={[
            { value: "mine", label: t("today.mine") },
            { value: "everybody", label: t("today.everybody") },
          ]}
        />
      </ListFilters>
      <ErrorAlert error={begin.error} />
      <DataList<CustomerInList>
        query={customers}
        state={{ ...state, filtered: false }}
        empty={t("today.empty")}
        columns={[
          {
            key: "name",
            title: t("vendor.name"),
            sorter: true,
            render: (_, customer) => (
              <Link to={path(`/customers/${customer.id}`)}>{customer.name}</Link>
            ),
          },
          {
            title: t("vendor.phone"),
            render: (_, { phone }) => <Phone number={phone} />,
          },
          {
            key: "next_contact_on",
            title: t("customer.nextContact"),
            sorter: true,
            render: (_, customer) => <NextContact customer={customer} />,
          },
          {
            title: t("customer.lastContact"),
            render: (_, { last_contact_at: at }) => (at ? moment(at) : "–"),
          },
          {
            title: t("customer.lastNote"),
            render: (_, { last_note }) => (
              <div className="interactions__text">{last_note ?? "–"}</div>
            ),
          },
          {
            title: t("customer.manager"),
            render: (_, c) => c.manager_name ?? "–",
          },
          {
            title: t("actions"),
            render: (_, customer) =>
              can("customers:update") && (
                <Button
                  size="small"
                  aria-label={`${t("today.done")}: ${customer.name}`}
                  onClick={() => void begin.run(customer.id)}
                >
                  {t("today.done")}
                </Button>
              ),
          },
        ]}
      />
      {dialog && (
        <InteractionDialog
          customer={dialog}
          onSaved={() =>
            void queryClient.invalidateQueries({
              queryKey: key("customers", "list"),
            })
          }
          onClose={close}
        />
      )}
    </>
  );
}

type Contact = components["schemas"]["ContactInList"];
const CONTACT_FILTERS = ["q"] as const;

/** Everybody who works at a customer (FR-CRM-02). */
export function ContactsPage() {
  const t = useT();
  const { api, key, path } = useCompany();
  const state = useListState(CONTACT_FILTERS);
  const query = {
    page: state.page,
    q: state.filters.q,
    sort: sorted(state.sort, ["name", "customer"]),
  };
  const contacts = useQuery({
    queryKey: key("customer-contacts", JSON.stringify(query)),
    queryFn: () => call(api.GET("/api/v1/customer-contacts", { params: { query } })),
    placeholderData: keepPreviousData,
  });
  return (
    <>
      <PageHeader title={t("contacts")} />
      <ListFilters state={state}>
        <SearchField
          label={t("contacts.search")}
          value={state.filters.q}
          onSearch={(q) => state.filter({ q })}
        />
      </ListFilters>
      <DataList<Contact>
        query={contacts}
        state={state}
        empty={t("contacts.empty")}
        columns={[
          { key: "name", title: t("name"), dataIndex: "name", sorter: true },
          {
            title: t("vendor.contact.title"),
            render: (_, c) => c.job_title ?? "–",
          },
          {
            key: "customer",
            title: t("customer"),
            sorter: true,
            render: (_, c) => (
              <Link to={path(`/customers/${c.customer_id}`)}>{c.customer_name}</Link>
            ),
          },
          {
            title: t("vendor.phone"),
            render: (_, { phone }) => <Phone number={phone} />,
          },
          {
            title: t("email"),
            render: (_, { email }) => <Mail address={email} />,
          },
        ]}
      />
    </>
  );
}
