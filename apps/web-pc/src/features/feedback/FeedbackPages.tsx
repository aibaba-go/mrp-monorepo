import { call } from "@mrp/api-client";
import {
  DataList,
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
import { Button, Select, Table, Typography, type TableProps } from "antd";
import { useState } from "react";
import { Link, useParams } from "react-router";

import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { useManagers } from "../crm/queries";
import "./feedback.css";
import { kindOptions, NewFeedback } from "./FeedbackDialogs";
import { FeedbackEditor } from "./FeedbackEditor";
import {
  FEEDBACK_STATUSES,
  FEEDBACK_TONES,
  KINDS,
  SOLUTIONS,
  type Feedback,
  type FeedbackInList,
} from "./fields";

const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
const SORTS = ["code", "reported_on"];
const FILTERS = ["q", "status", "kind", "manager"] as const;

export function FeedbackStatusTag({ status }: Pick<FeedbackInList, "status">) {
  const t = useT();
  return <StatusTag tone={FEEDBACK_TONES[status]}>{t(FEEDBACK_STATUSES[status])}</StatusTag>;
}

function useColumns(ofOneOrder: boolean): NonNullable<TableProps<FeedbackInList>["columns"]> {
  const t = useT();
  const { path } = useCompany();
  return [
    {
      key: "code",
      title: t("vendor.code"),
      sorter: !ofOneOrder,
      render: (_, one) => <Link to={path(`/feedback/${one.id}`)}>{one.code}</Link>,
    },
    ...(ofOneOrder
      ? []
      : [
          { title: t("customer"), dataIndex: "customer_name" },
          { title: t("order"), dataIndex: "order_code" },
        ]),
    { title: t("feedback.kind"), render: (_, one) => t(KINDS[one.kind]) },
    {
      title: t("feedback.text"),
      render: (_, one) => (
        <Typography.Paragraph className="feedback-text" ellipsis={{ rows: 2 }}>
          {one.text}
        </Typography.Paragraph>
      ),
    },
    { title: t("customer.status"), render: (_, one) => <FeedbackStatusTag {...one} /> },
    {
      title: t("feedback.solution"),
      render: (_, one) => (one.solution ? t(SOLUTIONS[one.solution]) : "–"),
    },
    {
      key: "reported_on",
      title: t("feedback.reportedOn"),
      sorter: !ofOneOrder,
      render: (_, one) => one.reported_on,
    },
    { title: t("feedback.manager"), render: (_, one) => one.manager_name ?? "–" },
  ];
}

/** PG-FBK-01 (FR-FBK-06). */
export function FeedbackListPage() {
  const t = useT();
  const { api, key } = useCompany();
  const managers = useManagers();
  const columns = useColumns(false);
  const state = useListState(FILTERS);
  const { filters, filter } = state;
  const query = {
    ...{ page: state.page, q: filters.q },
    status: known(FEEDBACK_STATUSES, filters.status),
    kind: known(KINDS, filters.kind),
    manager_id: UUID.test(filters.manager ?? "") ? filters.manager : undefined,
    sort: SORTS.includes(state.sort?.replace(/^-/, "") ?? "") ? state.sort : undefined,
  };
  const feedback = useQuery({
    queryKey: key("feedback", "list", JSON.stringify(query)),
    queryFn: () => call(api.GET("/api/v1/feedback", { params: { query } })),
    placeholderData: keepPreviousData,
  });
  return (
    <>
      <PageHeader title={t("feedback")} />
      <ListFilters state={state}>
        <SearchField
          label={t("feedback.search")}
          value={filters.q}
          onSearch={(q) => filter({ q })}
        />
        <Select
          allowClear
          aria-label={t("customer.status")}
          placeholder={t("customer.status")}
          value={query.status}
          onChange={(status?: string) => filter({ status })}
          options={Object.entries(FEEDBACK_STATUSES).map(([value, text]) => ({
            value,
            label: t(text),
          }))}
        />
        <Select
          allowClear
          aria-label={t("feedback.kind")}
          placeholder={t("feedback.kind")}
          value={query.kind}
          onChange={(kind?: string) => filter({ kind })}
          options={kindOptions(t)}
        />
        {managers.data && (
          <Select
            allowClear
            showSearch
            optionFilterProp="label"
            aria-label={t("feedback.manager")}
            placeholder={t("feedback.manager")}
            value={query.manager_id}
            onChange={(manager?: string) => filter({ manager })}
            options={managers.data.map(({ id, name }) => ({ value: id, label: name }))}
          />
        )}
      </ListFilters>
      <DataList<FeedbackInList>
        query={feedback}
        state={state}
        empty={t("feedback.empty")}
        columns={columns}
      />
    </>
  );
}

/** PG-FBK-02 */
export function FeedbackPage() {
  const { feedbackId = "" } = useParams();
  return <OneFeedback key={feedbackId} id={feedbackId} />;
}

function OneFeedback({ id }: { id: string }) {
  const { api, key } = useCompany();
  const query = useQuery({
    queryKey: key("feedback", "one", id),
    queryFn: async (): Promise<Feedback> => ({
      ...(await call(
        api.GET("/api/v1/feedback/{feedback_id}", { params: { path: { feedback_id: id } } }),
      )),
      deleted: false,
    }),
  });
  // Never edit what an earlier page has read: it may be out of date.
  if (!query.isFetchedAfterMount) return <Loading />;
  return <QueryView query={query}>{(one) => <FeedbackEditor feedback={one} />}</QueryView>;
}

/** On the page of an order that replaces goods: why it is there (AC-FBK-03). */
export function ReplacementFor({ orderId }: { orderId: string }) {
  const t = useT();
  const { api, can, key, path } = useCompany();
  const query = { replacement_id: orderId };
  const { data } = useQuery({
    queryKey: key("feedback", "list", "replaced-by", orderId),
    queryFn: () => call(api.GET("/api/v1/feedback", { params: { query } })),
    enabled: can("feedback:read"),
  });
  if (!data?.items.length) return null;
  return (
    <span>
      {t("feedback.replacementFor")}:{" "}
      {data.items.map(({ id, code }, place) => (
        <span key={id}>
          {place > 0 && ", "}
          <Link to={path(`/feedback/${id}`)}>{code}</Link>
        </span>
      ))}
    </span>
  );
}

/** On the page of an order of which something has left. */
export function FeedbackOfOrder(props: {
  order: { id: string; lines: { shipped: string }[] };
  unsaved: boolean;
}) {
  const { order, unsaved } = props;
  const t = useT();
  const { api, can, key } = useCompany();
  const columns = useColumns(true);
  const [adding, setAdding] = useState(false);
  const shown = can("feedback:read") && order.lines.some(({ shipped }) => shipped !== "0");
  const query = { order_id: order.id, page_size: 100 };
  const feedback = useQuery({
    queryKey: key("feedback", "list", "of", order.id),
    queryFn: () => call(api.GET("/api/v1/feedback", { params: { query } })),
    enabled: shown,
  });
  if (!shown) return null;
  return (
    <section className="stock-section" aria-label={t("feedback")}>
      <div className="stock-section__head">
        <Typography.Title level={2}>{t("feedback")}</Typography.Title>
        {can("feedback:create") && (
          <Button
            disabled={unsaved}
            title={unsaved ? t("quotation.saveFirst") : undefined}
            onClick={() => setAdding(true)}
          >
            {t("feedback.new")}
          </Button>
        )}
      </div>
      <QueryView query={feedback}>
        {({ items }) => (
          <Table<FeedbackInList>
            rowKey="id"
            size="small"
            pagination={false}
            scroll={{ x: "max-content" }}
            dataSource={items}
            locale={{ emptyText: t("feedback.empty") }}
            columns={columns}
          />
        )}
      </QueryView>
      {adding && <NewFeedback orderId={order.id} onClose={() => setAdding(false)} />}
    </section>
  );
}
