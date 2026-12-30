import { call } from "@mrp/api-client";
import {
  DataList,
  DecimalField,
  ErrorAlert,
  known,
  ListFilters,
  Loading,
  PageHeader,
  QueryView,
  SearchField,
  StatusTag,
  dayFromToday,
  useDecimal,
  useFormSubmit,
  useListState,
  useSubmissionKey,
  useUnsaved,
} from "@mrp/ui";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, Checkbox, Form, Input, Select, Space, Table, Typography } from "antd";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";

import { RecordField } from "../../components/fields";
import { isDecimal, plainNumber } from "../../components/quantities";
import { useAnswer } from "../../components/useAnswer";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import {
  PARTS_STATES,
  PARTS_TONES,
  PRODUCTION_STATUSES,
  type PlannedOrder,
  type Production,
  type ProductionInList,
} from "./fields";
import "./production.css";
import { ProductionEditor, ProductionStatusTag } from "./ProductionEditor";
import { useFindProducts, useProductionManagers } from "./queries";

const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
const DAY = /^\d{4}-\d{2}-\d{2}$/;
const SORTS = ["code", "item", "due_on"];
const FILTERS = ["q", "status", "manager"] as const;

/** PG-MFG-01 (FR-MFG-05). */
export function ProductionsPage() {
  const t = useT();
  const { api, can, key, path } = useCompany();
  const decimal = useDecimal();
  const navigate = useNavigate();
  const managers = useProductionManagers();
  const state = useListState(FILTERS);
  const { filters, filter } = state;
  const manager_id = UUID.test(filters.manager ?? "") ? filters.manager : undefined;
  const query = {
    ...{ page: state.page, q: filters.q, manager_id },
    sort: SORTS.includes(state.sort?.replace(/^-/, "") ?? "") ? state.sort : undefined,
    status: known(PRODUCTION_STATUSES, filters.status),
  };
  const orders = useQuery({
    queryKey: key("manufacturing-orders", "list", JSON.stringify(query)),
    queryFn: () => call(api.GET("/api/v1/manufacturing-orders", { params: { query } })),
    placeholderData: keepPreviousData,
  });
  return (
    <>
      <PageHeader
        title={t("productions")}
        actions={
          can("manufacturing_orders:create") &&
          can("items:read") && (
            <Button type="primary" onClick={() => void navigate(path("/manufacturing-orders/new"))}>
              {t("production.new")}
            </Button>
          )
        }
      />
      <ListFilters state={state}>
        <SearchField
          label={t("productions.search")}
          value={filters.q}
          onSearch={(q) => filter({ q })}
        />
        <Select
          allowClear
          aria-label={t("customer.status")}
          placeholder={t("customer.status")}
          value={query.status}
          onChange={(status?: string) => filter({ status })}
          options={Object.entries(PRODUCTION_STATUSES).map(([value, text]) => ({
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
      </ListFilters>
      <DataList<ProductionInList>
        query={orders}
        state={state}
        empty={t("productions.empty")}
        columns={[
          {
            key: "code",
            title: t("vendor.code"),
            sorter: true,
            render: (_, one) => (
              <Link to={path(`/manufacturing-orders/${one.id}`)}>{one.code}</Link>
            ),
          },
          {
            key: "item",
            title: t("production.product"),
            sorter: true,
            render: (_, one) => `${one.item_code} ${one.item_name}`,
          },
          {
            title: t("production.quantity"),
            align: "right",
            render: (_, one) => `${decimal(one.made_quantity ?? one.quantity)} ${one.unit_name}`,
          },
          { title: t("customer.status"), render: (_, one) => <ProductionStatusTag {...one} /> },
          {
            title: t("production.parts"),
            render: (_, { parts_state }) =>
              parts_state ? (
                <StatusTag tone={PARTS_TONES[parts_state]}>
                  {t(PARTS_STATES[parts_state])}
                </StatusTag>
              ) : (
                "–"
              ),
          },
          { title: t("production.startsOn"), render: (_, one) => one.starts_on ?? "–" },
          { key: "due_on", title: t("production.dueOn"), sorter: true, dataIndex: "due_on" },
          { title: t("customer.manager"), render: (_, one) => one.manager_name ?? "–" },
        ]}
      />
    </>
  );
}

interface NewValues {
  item_id?: string;
  quantity: string;
  due_on: string;
  starts_on?: string;
  notes?: string;
  with_parts?: boolean;
}

/** PG-MFG-02: what it needs and costs stands below while somebody types (FR-MFG-01 to 03). The
 * address may say what is needed, as from the requirements. */
export function NewProductionPage() {
  const t = useT();
  const { api, key, path } = useCompany();
  const [asked] = useSearchParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const submissionKey = useSubmissionKey();
  const findProducts = useFindProducts();
  const [form] = Form.useForm<NewValues>();
  const [changed, setChanged] = useState(false);
  const unsaved = useUnsaved(changed);
  const [made, setMade] = useState<string>();
  const wanted = asked.get("item") ?? "";
  const item = useQuery({
    queryKey: key("items", "one", wanted),
    queryFn: () =>
      call(api.GET("/api/v1/items/{item_id}", { params: { path: { item_id: wanted } } })),
    enabled: UUID.test(wanted),
  });
  const due = asked.get("due") ?? "";
  const quantity = asked.get("quantity") ?? "";
  const initial: NewValues = {
    item_id: UUID.test(wanted) ? wanted : undefined,
    quantity: isDecimal(quantity) ? quantity : "",
    due_on: DAY.test(due) && due >= dayFromToday() ? due : dayFromToday(),
    starts_on: "",
    with_parts: true,
  };
  const typed = (Form.useWatch([], form) as Partial<NewValues> | undefined) ?? initial;
  const amount = plainNumber(typed.quantity ?? "");
  const question =
    typed.item_id && isDecimal(amount) && Number(amount) > 0
      ? { item_id: typed.item_id, quantity: amount, with_parts: Boolean(typed.with_parts) }
      : undefined;
  const plan = useAnswer("manufacturing-orders", question, (body) =>
    call(api.POST("/api/v1/manufacturing-orders/plan", { body })),
  );
  useEffect(() => {
    if (made) void navigate(path(`/manufacturing-orders/${made}`), { replace: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, as soon as it is made
  }, [made]);
  const save = useFormSubmit(form, async (values: NewValues) => {
    const body = {
      item_id: values.item_id!,
      quantity: plainNumber(values.quantity),
      due_on: values.due_on,
      starts_on: values.starts_on || null,
      notes: values.notes?.trim() || null,
      with_parts: Boolean(values.with_parts),
    };
    const params = { header: { "idempotency-key": submissionKey(body) } };
    const order = await call(api.POST("/api/v1/manufacturing-orders", { params, body }));
    for (const list of ["manufacturing-orders", "stock", "customer-orders", "purchase-orders"])
      void queryClient.invalidateQueries({ queryKey: key(list) });
    unsaved.saved();
    setMade(order.id);
  });
  if (UUID.test(wanted) && item.isPending) return <Loading />;
  return (
    <>
      {unsaved.dialog}
      <PageHeader title={t("production.new")} />
      <Form<NewValues>
        className="record-form"
        name="production"
        form={form}
        layout="vertical"
        requiredMark={false}
        initialValues={initial}
        onValuesChange={() => setChanged(true)}
        onFinish={(values) => void save.run(values)}
      >
        <ErrorAlert error={save.error} />
        <div className="record-form__columns">
          <div>
            <RecordField
              name="item_id"
              label={t("production.product")}
              queryKey={key("items", "made")}
              find={findProducts}
              record={item.data}
            />
            <DecimalField name="quantity" label={t("production.quantity")} required="positive" />
          </div>
          <div>
            <Form.Item
              name="due_on"
              label={t("production.dueOn")}
              validateTrigger="onSubmit"
              rules={[{ required: true, message: t("required") }]}
            >
              <Input type="date" min="2000-01-01" max="2999-12-31" />
            </Form.Item>
            <Form.Item
              name="starts_on"
              label={t("production.startsOn")}
              extra={t("production.startsOn.hint")}
            >
              <Input type="date" min="2000-01-01" max="2999-12-31" />
            </Form.Item>
          </div>
        </div>
        <Form.Item name="with_parts" valuePropName="checked">
          <Checkbox>{t("production.withParts")}</Checkbox>
        </Form.Item>
        <Form.Item name="notes" label={t("production.notes")}>
          <Input.TextArea autoSize={{ minRows: 2, maxRows: 12 }} maxLength={5000} />
        </Form.Item>
        <ErrorAlert error={plan.error} />
        {!plan.error &&
          plan.data?.map((one, index) => <Planned key={index} plan={one} first={index === 0} />)}
        <Button type="primary" htmlType="submit" loading={save.pending}>
          {(plan.data?.length ?? 0) > 1
            ? t("production.createMany", { n: plan.data!.length })
            : t("production.create")}
        </Button>
      </Form>
    </>
  );
}

function Planned({ plan, first }: { plan: PlannedOrder; first: boolean }) {
  const t = useT();
  const decimal = useDecimal();
  const name = `${plan.item_code} ${plan.item_name}`;
  return (
    <section className="production-plan" aria-label={t("production.plan.of", { name })}>
      <Typography.Title level={2}>
        {first ? t("production.plan") : t("production.plan.of", { name })}
      </Typography.Title>
      {plan.bom_id === null && <Alert type="info" showIcon message={t("production.noBom")} />}
      <Space size={[24, 4]} wrap className="production-plan__facts">
        <span>{t("production.minutes", { n: decimal(plan.minutes) })}</span>
        {plan.cost != null && plan.per_piece != null && (
          <span>
            {t("production.cost")}: <strong>{decimal(plan.cost, 2)} THB</strong> (
            {t("production.perPiece", { cost: decimal(plan.per_piece, 2) })})
          </span>
        )}
        {plan.cost_is_complete === false && <span>{t("production.costUnknown")}</span>}
      </Space>
      {plan.parts.length > 0 && (
        <Table<PlannedOrder["parts"][number]>
          rowKey={(_, index) => String(index)}
          size="small"
          pagination={false}
          scroll={{ x: "max-content" }}
          dataSource={plan.parts}
          columns={[
            {
              title: t("log.kind.item"),
              render: (_, part) => `${part.item_code} ${part.item_name}`,
            },
            {
              title: t("production.needed"),
              align: "right",
              render: (_, part) => `${decimal(part.quantity)} ${part.unit_name}`,
            },
            {
              title: t("production.free"),
              align: "right",
              render: (_, part) => (part.is_stocked ? decimal(part.free) : "–"),
            },
            {
              title: t("stock.missing"),
              align: "right",
              render: (_, part) =>
                part.missing === "0" ? (
                  "–"
                ) : (
                  <StatusTag tone="warning">{decimal(part.missing)}</StatusTag>
                ),
            },
          ]}
        />
      )}
    </section>
  );
}

/** PG-MFG-03 */
export function ProductionPage() {
  const { orderId = "" } = useParams();
  return <OneProduction key={orderId} id={orderId} />;
}

function OneProduction({ id }: { id: string }) {
  const { api, key } = useCompany();
  const query = useQuery({
    queryKey: key("manufacturing-orders", "one", id),
    queryFn: async (): Promise<Production> => ({
      ...(await call(
        api.GET("/api/v1/manufacturing-orders/{order_id}", { params: { path: { order_id: id } } }),
      )),
      deleted: false,
    }),
  });
  // Never edit what an earlier page has read: it may be out of date.
  if (!query.isFetchedAfterMount) return <Loading />;
  return <QueryView query={query}>{(order) => <ProductionEditor order={order} />}</QueryView>;
}
