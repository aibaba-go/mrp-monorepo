import { call } from "@mrp/api-client";
import {
  DataList,
  dayFromToday,
  known,
  ListFilters,
  Loading,
  PageHeader,
  QueryView,
  SearchField,
  StatusTag,
  useListState,
} from "@mrp/ui";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Button, Select, Space, Table, Typography } from "antd";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";

import { RecordSelect } from "../../components/fields";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { useUnits } from "../items";
import "./crm.css";
import type { Customer } from "./fields";
import { InquiryEditor } from "./InquiryEditor";
import { INQUIRY_STATUSES, type InquiryInList } from "./inquiryFields";
import { pieces } from "./InquiryLines";
import { readCustomer, useFindCustomers, useManagers } from "./queries";

const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
const SORTS = ["code", "received_on", "wanted_on"];
const FILTERS = ["q", "status", "manager", "customer", "state"] as const;

/** Red when the day is over and the customer still waits. */
function Wanted({ inquiry }: { inquiry: InquiryInList }) {
  const { wanted_on: day, status } = inquiry;
  if (!day) return "–";
  const waits = status !== "won" && status !== "lost";
  return waits && day < dayFromToday() ? (
    <Typography.Text type="danger">{day}</Typography.Text>
  ) : (
    day
  );
}

/** PG-INQ-01 (FR-INQ-05). */
export function InquiriesPage() {
  const t = useT();
  const { api, can, key, path } = useCompany();
  const navigate = useNavigate();
  const managers = useManagers();
  const state = useListState(FILTERS);
  const { filters, filter } = state;
  const manager_id = UUID.test(filters.manager ?? "") ? filters.manager : undefined;
  const findCustomers = useFindCustomers();
  const customer_id = UUID.test(filters.customer ?? "") ? filters.customer : undefined;
  // its name, when the address has named it
  const customer = useQuery({
    queryKey: key("customers", "people", customer_id ?? ""),
    queryFn: () => readCustomer(api, customer_id!),
    enabled: customer_id !== undefined && can("customers:read"),
  });
  const query = {
    page: state.page,
    customer_id,
    q: filters.q,
    sort: SORTS.includes(state.sort?.replace(/^-/, "") ?? "") ? state.sort : undefined,
    status: known(INQUIRY_STATUSES, filters.status),
    manager_id,
    deleted: filters.state === "deleted" || undefined,
  };
  const inquiries = useQuery({
    queryKey: key("inquiries", "list", JSON.stringify(query)),
    queryFn: () => call(api.GET("/api/v1/inquiries", { params: { query } })),
    placeholderData: keepPreviousData,
  });
  return (
    <>
      <PageHeader
        title={t("inquiries")}
        actions={
          can("inquiries:create") && (
            <Button type="primary" onClick={() => void navigate(path("/inquiries/new"))}>
              {t("inquiry.new")}
            </Button>
          )
        }
      />
      <ListFilters state={state}>
        <SearchField
          label={t("inquiries.search")}
          value={filters.q}
          onSearch={(q) => filter({ q })}
        />
        <Select
          allowClear
          aria-label={t("customer.status")}
          placeholder={t("customer.status")}
          value={query.status}
          onChange={(status?: string) => filter({ status })}
          options={Object.entries(INQUIRY_STATUSES).map(([value, text]) => ({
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
          options={(managers.data ?? []).map(({ id, name }) => ({ value: id, label: name }))}
        />
        {can("customers:read") && (
          <RecordSelect
            allowClear
            label={t("customer")}
            placeholder={t("customer")}
            queryKey={key("customers")}
            find={findCustomers}
            record={customer.data}
            value={customer_id}
            onChange={(id) => filter({ customer: id })}
          />
        )}
        <Select
          allowClear
          aria-label={t("item.state")}
          placeholder={t("item.state")}
          value={query.deleted && "deleted"}
          onChange={(value?: string) => filter({ state: value })}
          options={[{ value: "deleted", label: t("inquiry.state.deleted") }]}
        />
      </ListFilters>
      <DataList<InquiryInList>
        query={inquiries}
        state={state}
        empty={t("inquiries.empty")}
        columns={[
          { key: "code", title: t("vendor.code"), dataIndex: "code", sorter: true },
          {
            title: t("inquiry.title"),
            render: (_, inquiry) => (
              <Space size={8} wrap>
                <Link to={path(`/inquiries/${inquiry.id}`)}>{inquiry.title}</Link>
                {inquiry.deleted && (
                  <StatusTag tone="neutral">{t("inquiry.state.deleted")}</StatusTag>
                )}
              </Space>
            ),
          },
          { title: t("customer"), dataIndex: "customer_name" },
          { title: t("customer.status"), render: (_, { status }) => t(INQUIRY_STATUSES[status]) },
          {
            key: "received_on",
            title: t("inquiry.received"),
            dataIndex: "received_on",
            sorter: true,
          },
          {
            key: "wanted_on",
            title: t("inquiry.wanted"),
            sorter: true,
            render: (_, inquiry) => <Wanted inquiry={inquiry} />,
          },
          { title: t("customer.manager"), render: (_, one) => one.manager_name ?? "–" },
        ]}
      />
    </>
  );
}

/** PG-INQ-02, new; `?customer=` names the customer to begin with. */
export function NewInquiryPage() {
  const customerId = useSearchParams()[0].get("customer") ?? "";
  const { api, key } = useCompany();
  const units = useUnits();
  const customer = useQuery({
    queryKey: key("customers", "people", customerId),
    queryFn: () => readCustomer(api, customerId),
    enabled: customerId !== "",
  });
  const editor = (chosen?: Customer) => (
    <QueryView query={units}>
      {(all) => <InquiryEditor key={customerId} customer={chosen} unitId={pieces(all)} />}
    </QueryView>
  );
  return customerId ? <QueryView query={customer}>{editor}</QueryView> : editor();
}

/** PG-INQ-02 */
export function InquiryPage() {
  const { inquiryId = "" } = useParams();
  return <OneInquiry key={inquiryId} id={inquiryId} />;
}

function OneInquiry({ id }: { id: string }) {
  const { api, key } = useCompany();
  const query = useQuery({
    queryKey: key("inquiries", "one", id),
    queryFn: () =>
      call(api.GET("/api/v1/inquiries/{inquiry_id}", { params: { path: { inquiry_id: id } } })),
  });
  // Never edit what an earlier page has read: it may be out of date.
  if (!query.isFetchedAfterMount) return <Loading />;
  return <QueryView query={query}>{(inquiry) => <InquiryEditor inquiry={inquiry} />}</QueryView>;
}

const SHOWN = 10;

/** On the page of a customer (AC-INQ-09). */
export function InquiriesOfCustomer({ customer }: { customer: Customer }) {
  const t = useT();
  const { api, can, key, path } = useCompany();
  const navigate = useNavigate();
  const query = { customer_id: customer.id, page_size: SHOWN };
  const inquiries = useQuery({
    queryKey: key("inquiries", "list", "of", customer.id),
    queryFn: () => call(api.GET("/api/v1/inquiries", { params: { query } })),
  });
  return (
    <section className="interactions" aria-label={t("inquiries")}>
      <div className="interactions__header">
        <Typography.Title level={2}>{t("inquiries")}</Typography.Title>
        {can("inquiries:create") && !customer.deleted && (
          <Button onClick={() => void navigate(path(`/inquiries/new?customer=${customer.id}`))}>
            {t("inquiry.new")}
          </Button>
        )}
      </div>
      <QueryView query={inquiries}>
        {({ items, total }) => (
          <>
            <Table<InquiryInList>
              rowKey="id"
              size="small"
              dataSource={items}
              pagination={false}
              locale={{ emptyText: t("inquiries.empty") }}
              columns={[
                { title: t("vendor.code"), dataIndex: "code" },
                {
                  title: t("inquiry.title"),
                  render: (_, one) => <Link to={path(`/inquiries/${one.id}`)}>{one.title}</Link>,
                },
                {
                  title: t("customer.status"),
                  render: (_, { status }) => t(INQUIRY_STATUSES[status]),
                },
                { title: t("inquiry.received"), dataIndex: "received_on" },
                {
                  title: t("inquiry.wanted"),
                  render: (_, inquiry) => <Wanted inquiry={inquiry} />,
                },
              ]}
            />
            {total > SHOWN && (
              <Link to={path(`/inquiries?customer=${customer.id}`)}>
                {t("inquiries.all", { n: total })}
              </Link>
            )}
          </>
        )}
      </QueryView>
    </section>
  );
}
