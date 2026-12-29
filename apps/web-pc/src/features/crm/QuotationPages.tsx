import { call } from "@mrp/api-client";
import {
  DataList,
  ErrorAlert,
  FormDialog,
  known,
  ListFilters,
  Loading,
  PageHeader,
  QueryView,
  SearchField,
  StatusTag,
  useDecimal,
  useDialog,
  useListState,
  useSubmissionKey,
  useSubmit,
} from "@mrp/ui";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, Form, Input, Select, Space, Table, Typography } from "antd";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

import { RecordField, RecordSelect } from "../../components/fields";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import "./crm.css";
import { readCustomer, useFindCustomers, useManagers } from "./queries";
import { QuotationStatusTag } from "./QuotationContent";
import { QuotationEditor } from "./QuotationEditor";
import { QUOTATION_STATUSES, type QuotationInList } from "./quotationFields";

const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
const SORTS = ["code", "valid_until"];
// `inquiry` only comes with an address, from the page of an inquiry
const FILTERS = ["q", "status", "manager", "customer", "inquiry", "state"] as const;
const uuid = (text?: string) => (UUID.test(text ?? "") ? text : undefined);

type Beginning = { inquiry_id?: string; customer_id?: string; title?: string };

/** Makes a quotation and opens it, after its dialog is closed: until then the dialog would ask
 * about what was typed. */
function useBegin(close?: () => void) {
  const { api, key, path } = useCompany();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const submissionKey = useSubmissionKey();
  const [made, setMade] = useState<string>();
  useEffect(() => {
    if (made) void navigate(path(`/quotations/${made}`));
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, as soon as it is made
  }, [made]);
  return async (body: Beginning) => {
    const params = { header: { "idempotency-key": submissionKey(body) } };
    const { id } = await call(api.POST("/api/v1/quotations", { params, body }));
    void queryClient.invalidateQueries({ queryKey: key("quotations", "list") });
    close?.();
    setMade(id);
  };
}

function useGross() {
  const decimal = useDecimal();
  return ({ gross, currency }: QuotationInList) =>
    gross == null ? "–" : `${decimal(gross, 2)} ${currency}`;
}

/** PG-INQ-03 (FR-INQ-15). */
export function QuotationsPage() {
  const t = useT();
  const { api, can, key, path } = useCompany();
  const gross = useGross();
  const managers = useManagers();
  const findCustomers = useFindCustomers();
  const { dialog, open, close } = useDialog<true>();
  const begin = useBegin(close);
  const state = useListState(FILTERS);
  const { filters, filter } = state;
  const [manager_id, customer_id] = [uuid(filters.manager), uuid(filters.customer)];
  // its name, when the address has named it
  const customer = useQuery({
    queryKey: key("customers", "people", customer_id ?? ""),
    queryFn: () => readCustomer(api, customer_id!),
    enabled: customer_id !== undefined && can("customers:read"),
  });
  const query = {
    ...{ page: state.page, q: filters.q, manager_id, customer_id },
    inquiry_id: uuid(filters.inquiry),
    sort: SORTS.includes(state.sort?.replace(/^-/, "") ?? "") ? state.sort : undefined,
    status: known(QUOTATION_STATUSES, filters.status),
    deleted: filters.state === "deleted" || undefined,
  };
  const quotations = useQuery({
    queryKey: key("quotations", "list", JSON.stringify(query)),
    queryFn: () => call(api.GET("/api/v1/quotations", { params: { query } })),
    placeholderData: keepPreviousData,
  });
  return (
    <>
      <PageHeader
        title={t("quotations")}
        actions={
          can("quotations:create") &&
          can("customers:read") && (
            <Button type="primary" onClick={() => open(true)}>
              {t("quotation.new")}
            </Button>
          )
        }
      />
      <ListFilters state={state}>
        <SearchField
          label={t("quotations.search")}
          value={filters.q}
          onSearch={(q) => filter({ q })}
        />
        <Select
          allowClear
          aria-label={t("customer.status")}
          placeholder={t("customer.status")}
          value={query.status}
          onChange={(status?: string) => filter({ status })}
          options={(["draft", "sent", "accepted", "rejected"] as const).map((value) => ({
            value,
            label: t(QUOTATION_STATUSES[value]),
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
          options={[{ value: "deleted", label: t("quotation.state.deleted") }]}
        />
      </ListFilters>
      <DataList<QuotationInList>
        query={quotations}
        state={state}
        empty={t("quotations.empty")}
        columns={[
          { key: "code", title: t("vendor.code"), dataIndex: "code", sorter: true },
          {
            title: t("inquiry.title"),
            render: (_, one) => (
              <Space size={8} wrap>
                <Link to={path(`/quotations/${one.id}`)}>{one.title}</Link>
                {one.deleted && (
                  <StatusTag tone="neutral">{t("quotation.state.deleted")}</StatusTag>
                )}
              </Space>
            ),
          },
          { title: t("customer"), dataIndex: "customer_name" },
          { title: t("recipe.version"), dataIndex: "number", align: "right" },
          { title: t("customer.status"), render: (_, one) => <QuotationStatusTag {...one} /> },
          { title: t("quotation.gross"), align: "right", render: (_, one) => gross(one) },
          {
            key: "valid_until",
            title: t("quotation.validUntil"),
            sorter: true,
            render: (_, one) => one.valid_until ?? "–",
          },
          { title: t("customer.manager"), render: (_, one) => one.manager_name ?? "–" },
        ]}
      />
      {dialog && <NewQuotationDialog begin={begin} onClose={close} />}
    </>
  );
}

function NewQuotationDialog(props: {
  customer?: { id: string; code: string; name: string };
  begin: (body: Beginning) => Promise<void>;
  onClose: () => void;
}) {
  const { customer, begin, onClose } = props;
  const t = useT();
  const { key } = useCompany();
  const findCustomers = useFindCustomers();
  return (
    <FormDialog<{ customer_id: string; title: string }>
      title={t("quotation.new")}
      action={t("quotation.begin")}
      initialValues={{ customer_id: customer?.id }}
      submit={({ customer_id, title }) => begin({ customer_id, title: title.trim() })}
      onClose={onClose}
    >
      <RecordField
        name="customer_id"
        label={t("customer")}
        queryKey={key("customers")}
        find={findCustomers}
        record={customer}
      />
      <Form.Item
        name="title"
        label={t("inquiry.title")}
        validateTrigger="onSubmit"
        rules={[{ required: true, whitespace: true, message: t("required") }]}
      >
        <Input autoComplete="off" maxLength={200} />
      </Form.Item>
    </FormDialog>
  );
}

/** PG-INQ-04 */
export function QuotationPage() {
  const { quotationId = "" } = useParams();
  return <OneQuotation key={quotationId} id={quotationId} />;
}

function OneQuotation({ id }: { id: string }) {
  const { api, key } = useCompany();
  const query = useQuery({
    queryKey: key("quotations", "one", id),
    queryFn: () =>
      call(
        api.GET("/api/v1/quotations/{quotation_id}", { params: { path: { quotation_id: id } } }),
      ),
  });
  // Never edit what an earlier page has read: it may be out of date.
  if (!query.isFetchedAfterMount) return <Loading />;
  return (
    <QueryView query={query}>{(quotation) => <QuotationEditor quotation={quotation} />}</QueryView>
  );
}

const SHOWN = 10;

/** On the page of a customer or of an inquiry (FR-INQ-14). */
export function QuotationsOf(props: {
  customer?: { id: string; code: string; name: string; deleted: boolean };
  inquiry?: { id: string; deleted: boolean };
  /** Something was typed on the page and not saved: it would not be in the quotation. */
  unsaved?: boolean;
}) {
  const { customer, inquiry, unsaved } = props;
  const t = useT();
  const { api, can, key, path } = useCompany();
  const gross = useGross();
  const { dialog, open, close } = useDialog<true>();
  const begin = useBegin(close);
  const start = useSubmit((id: string) => begin({ inquiry_id: id }));
  const query = { customer_id: customer?.id, inquiry_id: inquiry?.id, page_size: SHOWN };
  const quotations = useQuery({
    queryKey: key("quotations", "list", "of", customer?.id ?? inquiry!.id),
    queryFn: () => call(api.GET("/api/v1/quotations", { params: { query } })),
  });
  const deleted = (customer ?? inquiry)!.deleted;
  return (
    <section className="interactions" aria-label={t("quotations")}>
      <div className="interactions__header">
        <Typography.Title level={2}>{t("quotations")}</Typography.Title>
        {can("quotations:create") && !deleted && (
          <Button
            loading={start.pending}
            disabled={unsaved}
            title={unsaved ? t("quotation.saveFirst") : undefined}
            onClick={() => (inquiry ? void start.run(inquiry.id) : open(true))}
          >
            {t("quotation.new")}
          </Button>
        )}
      </div>
      <ErrorAlert error={start.error} />
      <QueryView query={quotations}>
        {({ items, total }) => (
          <>
            <Table<QuotationInList>
              rowKey="id"
              size="small"
              dataSource={items}
              pagination={false}
              locale={{ emptyText: t("quotations.empty") }}
              columns={[
                { title: t("vendor.code"), dataIndex: "code" },
                {
                  title: t("inquiry.title"),
                  render: (_, one) => <Link to={path(`/quotations/${one.id}`)}>{one.title}</Link>,
                },
                { title: t("recipe.version"), dataIndex: "number", align: "right" },
                {
                  title: t("customer.status"),
                  render: (_, one) => <QuotationStatusTag {...one} />,
                },
                { title: t("quotation.gross"), align: "right", render: (_, one) => gross(one) },
                { title: t("quotation.validUntil"), render: (_, one) => one.valid_until ?? "–" },
              ]}
            />
            {total > SHOWN && (
              <Link
                to={path(
                  `/quotations?${customer ? `customer=${customer.id}` : `inquiry=${inquiry!.id}`}`,
                )}
              >
                {t("quotations.all", { n: total })}
              </Link>
            )}
          </>
        )}
      </QueryView>
      {dialog && customer && (
        <NewQuotationDialog customer={customer} begin={begin} onClose={close} />
      )}
    </section>
  );
}
