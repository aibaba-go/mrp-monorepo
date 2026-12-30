import { call, type components } from "@mrp/api-client";
import { QueryView, useDecimal } from "@mrp/ui";
import { useQuery } from "@tanstack/react-query";
import { Alert, Table, Typography } from "antd";

import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import "./feedback.css";

type Compared = components["schemas"]["OrderComparison"];

/** What was promised and quoted, and what has become of it (FR-FBK-05). */
export function Comparison({ orderId }: { orderId: string }) {
  const t = useT();
  const { api, key } = useCompany();
  const query = useQuery({
    queryKey: key("customer-orders", "comparison", orderId),
    queryFn: () =>
      call(
        api.GET("/api/v1/customer-orders/{order_id}/comparison", {
          params: { path: { order_id: orderId } },
        }),
      ),
  });
  return (
    <section className="stock-section comparison" aria-label={t("comparison")}>
      <Typography.Title level={2}>{t("comparison")}</Typography.Title>
      <QueryView query={query}>
        {(found) => (
          <>
            <Days found={found} />
            {found.costs && <Costs costs={found.costs} />}
          </>
        )}
      </QueryView>
    </section>
  );
}

function Days({ found }: { found: Compared }) {
  const t = useT();
  const { due_on, ready_on, shipped_on, delivered_on, days_late } = found;
  const inTime = () => {
    if (days_late == null) return "";
    if (days_late > 0) return ` (${t("comparison.late", { n: days_late })})`;
    if (days_late < 0) return ` (${t("comparison.early", { n: -days_late })})`;
    return ` (${t("comparison.onTime")})`;
  };
  return (
    <dl className="feedback-facts">
      <dt>{t("order.deliverOn")}</dt>
      <dd>{due_on ?? "–"}</dd>
      <dt>{t("shipment.shippedAt")}</dt>
      <dd>{(ready_on ?? shipped_on) + inTime()}</dd>
      {ready_on && ready_on !== shipped_on && (
        <>
          <dt>{t("comparison.lastShipped")}</dt>
          <dd>{shipped_on}</dd>
        </>
      )}
      <dt>{t("shipment.deliveredOn")}</dt>
      <dd>{delivered_on ?? "–"}</dd>
    </dl>
  );
}

function Costs({ costs }: { costs: NonNullable<Compared["costs"]> }) {
  const t = useT();
  const decimal = useDecimal();
  const { can } = useCompany();
  const percent = (margin: string | null) => (margin == null ? "–" : `${decimal(margin, 1)} %`);
  const money = (amount: string) => decimal(amount, 2);
  const rows = [
    {
      ...{ key: "costs", name: t("comparison.costs") },
      ...{ quoted: money(costs.quoted), actual: money(costs.actual) },
      difference: `${costs.more.startsWith("-") ? "" : "+"}${money(costs.more)}`,
    },
    ...(can("prices:read")
      ? [
          {
            ...{ key: "margin", name: t("comparison.margin") },
            ...{ quoted: percent(costs.quoted_margin), actual: percent(costs.actual_margin) },
            difference: "",
          },
        ]
      : []),
  ];
  const align = "right" as const;
  return (
    <>
      <Table
        size="small"
        pagination={false}
        scroll={{ x: "max-content" }}
        dataSource={rows}
        columns={[
          { title: t("comparison.of"), dataIndex: "name" },
          { title: t("comparison.quoted"), dataIndex: "quoted", align },
          { title: t("comparison.actual"), dataIndex: "actual", align },
          { title: t("comparison.difference"), dataIndex: "difference", align },
        ]}
      />
      {!costs.is_complete && (
        <Alert
          type="info"
          showIcon
          message={t("comparison.incomplete")}
          style={{ marginTop: 12 }}
        />
      )}
    </>
  );
}
