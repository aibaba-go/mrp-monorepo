import { call, type components } from "@mrp/api-client";
import { QueryView, useDecimal } from "@mrp/ui";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Alert, Button, Form, Input, Radio, Table, Typography } from "antd";
import { useState } from "react";
import { Link } from "react-router";

import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import "./costing.css";

type Schemas = components["schemas"];
type Estimate = Schemas["Estimate"];

const MOST = 5;
const NUMBER = /^(?=.*[1-9])[0-9]{1,14}(\.[0-9]{1,4})?$/;
/** As the server writes numbers: 10, not 010 or 10.0. */
const plain = (text: string) =>
  NUMBER.test(text) ? text.replace(/^0+(?=\d)/, "").replace(/(\.\d*?)0+$/, "$1").replace(/\.$/, "") : text;
const split = (text = "") => [
  ...new Set(
    text
      // 1,500 is one number, which is refused, and not 1 and 500
      .split(/[\s;]+|,(?=\s|$)/)
      .filter(Boolean)
      .map(plain),
  ),
];

/** What the product of a BOM costs in several quantities (FR-CST-01). */
export function CostEstimate(props: {
  bom: { id: string; version: number };
  /** Something was typed and not saved: it does not count here. */
  unsaved: boolean;
}) {
  const { bom, unsaved } = props;
  const t = useT();
  const { api, key } = useCompany();
  const [quantities, setQuantities] = useState(["1", "10", "100"]);
  const [chosen, setChosen] = useState("1");
  const estimates = useQuery({
    queryKey: key("costs", "estimate", bom.id, String(bom.version), ...quantities),
    queryFn: () => {
      const params = { path: { bom_id: bom.id }, query: { quantity: quantities } };
      return call(api.GET("/api/v1/boms/{bom_id}/cost", { params }));
    },
    placeholderData: keepPreviousData,
  });
  return (
    <section className="costing" aria-label={t("cost")}>
      <Typography.Title level={2}>{t("cost")}</Typography.Title>
      <Form<{ pieces: string }>
        name="cost"
        layout="inline"
        requiredMark={false}
        initialValues={{ pieces: quantities.join(", ") }}
        onFinish={({ pieces }) => {
          const wanted = split(pieces);
          setQuantities(wanted);
          if (!wanted.includes(chosen)) setChosen(wanted[0]!);
        }}
      >
        <Form.Item
          name="pieces"
          label={t("cost.pieces")}
          validateTrigger="onSubmit"
          rules={[
            {
              validator: (_, text?: string) => {
                const wanted = split(text);
                const fine = wanted.length > 0 && wanted.length <= MOST;
                return fine && wanted.every((one) => NUMBER.test(one))
                  ? Promise.resolve()
                  : Promise.reject(new Error(t("cost.pieces.wrong", { most: MOST })));
              },
            },
          ]}
        >
          <Input autoComplete="off" />
        </Form.Item>
        <Button htmlType="submit">{t("cost.calculate")}</Button>
      </Form>
      {unsaved && <Alert type="info" showIcon message={t("cost.unsaved")} />}
      <QueryView query={estimates}>
        {(found) => {
          const one = found.find(({ quantity }) => quantity === chosen) ?? found[0]!;
          return (
            <>
              <Summary
                estimates={found}
                chosen={one.quantity}
                choose={setChosen}
                loading={estimates.isPlaceholderData}
              />
              <Problems estimate={one} />
              <Details estimate={one} />
            </>
          );
        }}
      </QueryView>
    </section>
  );
}

function Summary(props: {
  estimates: Estimate[];
  chosen: string;
  choose: (quantity: string) => void;
  loading: boolean;
}) {
  const t = useT();
  const decimal = useDecimal();
  /** Sums without what is not known must not look like the whole. */
  const money = (value: string, whole = true) => `${whole ? "" : "≥ "}${decimal(value, 2)}`;
  return (
    <Table<Estimate>
      rowKey="quantity"
      size="small"
      loading={props.loading}
      dataSource={props.estimates}
      pagination={false}
      columns={[
        {
          title: t("cost.pieces.one"),
          render: (_, { quantity }) => (
            <Radio
              checked={quantity === props.chosen}
              onChange={() => props.choose(quantity)}
              aria-label={t("cost.details", { quantity: decimal(quantity) })}
            >
              {decimal(quantity)}
            </Radio>
          ),
        },
        {
          title: t("cost.materials"),
          align: "right",
          render: (_, e) => money(e.materials, e.complete),
        },
        { title: t("cost.operations"), align: "right", render: (_, e) => money(e.operations) },
        {
          title: `${t("cost.total")} (THB)`,
          align: "right",
          render: (_, e) => money(e.total, e.complete),
        },
        {
          title: `${t("cost.perPiece")} (THB)`,
          align: "right",
          render: (_, e) => <strong>{money(e.per_piece, e.complete)}</strong>,
        },
        {
          title: t("cost.leadTime"),
          align: "right",
          render: (_, { lead_time_days: days }) =>
            days == null ? "–" : t("days.count", { days }),
        },
      ]}
    />
  );
}

function Problems({ estimate }: { estimate: Estimate }) {
  const t = useT();
  const { path } = useCompany();
  const problems = estimate.part_costs.filter(({ problem }) => problem);
  const { without_routing: without } = estimate;
  return (
    <>
      {problems.length > 0 && (
        <Alert
          type="warning"
          showIcon
          message={t("cost.incomplete")}
          description={
            <ul className="costing__problems">
              {problems.map((part) => (
                <li key={part.item_id}>
                  <Link to={path(`/items/${part.item_id}`)}>
                    {part.item_code} {part.item_name}
                  </Link>
                  : {t(`cost.problem.${part.problem!}`, { currency: part.currency ?? "" })}
                </li>
              ))}
            </ul>
          }
        />
      )}
      {without.length > 0 && (
        <Alert
          type="info"
          showIcon
          message={t("cost.noRouting", { names: without.join(", ") })}
        />
      )}
      {!estimate.lead_time_complete && (
        <Typography.Paragraph type="secondary">{t("cost.leadTime.unknown")}</Typography.Paragraph>
      )}
    </>
  );
}

function Details({ estimate }: { estimate: Estimate }) {
  const t = useT();
  const { path } = useCompany();
  const decimal = useDecimal();
  const pieces = decimal(estimate.quantity);
  return (
    <>
      <Typography.Title level={3}>{t("cost.materials.for", { pieces })}</Typography.Title>
      <Table<Schemas["PartCost"]>
        rowKey="item_id"
        size="small"
        dataSource={estimate.part_costs}
        pagination={estimate.part_costs.length > 50 && { pageSize: 50, showSizeChanger: false }}
        columns={[
          {
            title: t("bom.part"),
            render: (_, part) => (
              <Link to={path(`/items/${part.item_id}`)}>
                {part.item_code} {part.item_name}
              </Link>
            ),
          },
          {
            title: t("bom.tree.needed"),
            align: "right",
            render: (_, part) => `${decimal(part.quantity)} ${part.unit_name}`,
          },
          { title: t("vendor"), render: (_, part) => part.vendor_name ?? "–" },
          {
            title: t("term.price"),
            align: "right",
            render: (_, { price, currency, price_unit }) =>
              price == null ? "–" : `${decimal(price, 2)} ${currency} / ${price_unit}`,
          },
          {
            title: `${t("cost.amount")} (THB)`,
            align: "right",
            render: (_, { cost }) => (cost == null ? t("cost.unknown") : decimal(cost, 2)),
          },
        ]}
      />
      {estimate.operation_costs.length > 0 && (
        <>
          <Typography.Title level={3}>{t("cost.operations.for", { pieces })}</Typography.Title>
          <Table<Schemas["OperationCost"] & { key: number }>
            size="small"
            dataSource={estimate.operation_costs.map((one, key) => ({ ...one, key }))}
            pagination={
              estimate.operation_costs.length > 50 && { pageSize: 50, showSizeChanger: false }
            }
            columns={[
              {
                title: t("operation.description"),
                render: (_, o) => `${o.work_center_name}: ${o.description}`,
              },
              {
                title: t("recipe.product"),
                render: (_, o) => (
                  <>
                    {decimal(o.quantity)} × {o.item_name} (
                    <Link to={path(`/routings/${o.routing_id}`)}>{o.routing_code}</Link>)
                  </>
                ),
              },
              {
                title: t("cost.time"),
                align: "right",
                render: (_, { minutes }) => `${decimal(minutes)} ${t("minutes")}`,
              },
              {
                title: `${t("cost.amount")} (THB)`,
                align: "right",
                render: (_, { cost }) => decimal(cost, 2),
              },
            ]}
          />
        </>
      )}
    </>
  );
}
