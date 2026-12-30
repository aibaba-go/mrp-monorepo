import { StatusTag, useDecimal } from "@mrp/ui";
import { Descriptions, Table, Typography } from "antd";
import { Link } from "react-router";

import { DocumentTotals } from "../../components/DocumentTotals";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { itemsOf, ItemLinks } from "./InquiryLines";
import { ORDER_STATUSES, type Order, type OrderInList, type OrderLine } from "./orderFields";

const TONES = {
  draft: "neutral",
  confirmed: "warning",
  preparing: "warning",
  ready: "success",
  shipped: "success",
  closed: "neutral",
  canceled: "neutral",
} as const;

export function OrderStatusTag(props: Pick<OrderInList, "status" | "is_overdue">) {
  const t = useT();
  return (
    <>
      <StatusTag tone={TONES[props.status]}>{t(ORDER_STATUSES[props.status])}</StatusTag>
      {props.is_overdue && (
        <>
          {" "}
          <StatusTag tone="warning">{t("order.overdue")}</StatusTag>
        </>
      )}
    </>
  );
}

/** Which BOM a line is made by, since the order was confirmed (FR-SAL-09). */
export function LineBom({ line }: { line: OrderLine }) {
  const t = useT();
  const { can, path } = useCompany();
  if (!line.bom_id) return null;
  const text = t("order.bom", { code: line.bom_code ?? "", n: line.bom_revision ?? "" });
  return (
    <div>
      {can("boms:read") ? <Link to={path(`/boms/${line.bom_id}`)}>{text}</Link> : text}
      {!line.bom_is_current && (
        <>
          {" "}
          <StatusTag tone="warning">{t("order.bom.changed")}</StatusTag>
        </>
      )}
    </div>
  );
}

/** An order to read: a canceled one, or for somebody who may not change it. */
export function OrderContent({ order }: { order: Order }) {
  const t = useT();
  const decimal = useDecimal();
  const items = new Map(itemsOf(order.lines).map((item) => [item.id, item]));
  const prices = useCompany().can("prices:read");
  const facts: [string, string | null | undefined][] = [
    [t("order.reference"), order.customer_reference],
    [t("order.deliverOn"), order.deliver_on],
    [t("inquiry.contact"), order.contact_name],
    [t("order.deliveryTerms"), order.delivery_terms],
    [t("order.shippingAddress"), order.shipping_address],
    [
      t("vendor.paymentDays"),
      order.payment_days == null
        ? null
        : `${order.payment_days} ${t("days")} · ${t(`vendor.paymentFrom.${order.payment_from}`)}`,
    ],
    [t("quotation.notes"), order.notes],
    [t("order.internalNotes"), order.internal_notes],
  ];
  return (
    <div className="quotation-content">
      <Descriptions
        column={{ xs: 1, md: 2 }}
        items={facts.map(([label, value]) => ({
          key: label,
          label,
          children: <span className="interactions__text">{value ?? "–"}</span>,
        }))}
      />
      <Table<OrderLine>
        rowKey="id"
        size="small"
        pagination={false}
        scroll={{ x: "max-content" }}
        dataSource={order.lines}
        locale={{ emptyText: t("order.lines.none") }}
        columns={[
          { title: "#", render: (_, _line, index) => index + 1 },
          {
            title: t("inquiry.requirement"),
            render: (_, line) => (
              <>
                <div className="interactions__text">{line.description}</div>
                {line.item_id && <ItemLinks item={items.get(line.item_id)!} />}
                <LineBom line={line} />
              </>
            ),
          },
          {
            title: t("stock.quantity"),
            align: "right",
            render: (_, line) => `${decimal(line.quantity)} ${line.unit_name}`,
          },
          {
            title: t("order.deliverOn"),
            render: (_, line) => line.deliver_on ?? order.deliver_on ?? "–",
          },
          ...(prices
            ? [
                {
                  title: t("quotation.unitPrice"),
                  align: "right" as const,
                  render: (_: unknown, { price }: OrderLine) =>
                    price == null ? "–" : decimal(price, 2),
                },
                {
                  title: t("quotation.lineDiscount"),
                  align: "right" as const,
                  render: (_: unknown, { discount }: OrderLine) =>
                    Number(discount) ? `${discount} %` : "–",
                },
                {
                  title: `${t("quotation.amount")} (${order.currency})`,
                  align: "right" as const,
                  render: (_: unknown, { amount }: OrderLine) =>
                    amount == null ? "–" : decimal(amount, 2),
                },
              ]
            : []),
        ]}
      />
      {prices ? (
        <DocumentTotals
          totals={order.totals}
          currency={order.currency}
          discount={order.discount}
          taxRate={order.tax_rate}
          without={t("order.noTotal")}
        />
      ) : (
        <Typography.Paragraph type="secondary">{t("order.pricesHidden")}</Typography.Paragraph>
      )}
    </div>
  );
}
