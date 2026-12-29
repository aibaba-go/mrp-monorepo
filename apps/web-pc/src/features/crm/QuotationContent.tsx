import { StatusTag, useDecimal } from "@mrp/ui";
import { Descriptions, Table, Typography } from "antd";

import { useT } from "../../i18n";
import { itemsOf, ItemLinks } from "./InquiryLines";
import {
  QUOTATION_STATUSES,
  type QuotationContent as Content,
  type QuotationInList,
} from "./quotationFields";

const TONES = {
  draft: "neutral",
  sent: "warning",
  accepted: "success",
  rejected: "neutral",
  replaced: "neutral",
} as const;

export function QuotationStatusTag(props: Pick<QuotationInList, "status" | "is_expired">) {
  const { status, is_expired } = props;
  const t = useT();
  return (
    <>
      <StatusTag tone={TONES[status]}>{t(QUOTATION_STATUSES[status])}</StatusTag>
      {is_expired && (
        <>
          {" "}
          <StatusTag tone="neutral">{t("quotation.expired")}</StatusTag>
        </>
      )}
    </>
  );
}

type Totals = NonNullable<Content["totals"]>;

export function QuotationTotals(props: {
  totals?: Totals | null;
  currency: string;
  discount?: string;
  taxRate?: string;
  /** Why there may be none. */
  without: string;
}) {
  const { totals, currency, discount, taxRate, without } = props;
  const t = useT();
  const decimal = useDecimal();
  if (!totals) return <Typography.Paragraph type="secondary">{without}</Typography.Paragraph>;
  const rows: [string, string][] = [
    [t("quotation.linesTotal"), decimal(totals.lines_total, 2)],
    ...(Number(totals.discount)
      ? [
          [
            t("quotation.discountOf", { percent: discount ?? "" }),
            `−${decimal(totals.discount, 2)}`,
          ] as [string, string],
        ]
      : []),
    [t("quotation.taxOf", { percent: taxRate ?? "" }), decimal(totals.tax, 2)],
  ];
  return (
    <dl className="quotation-totals">
      {rows.map(([name, value]) => (
        <div key={name}>
          <dt>{name}</dt>
          <dd>{value}</dd>
        </div>
      ))}
      <div className="quotation-totals__gross">
        <dt>{t("quotation.gross")}</dt>
        <dd>
          {decimal(totals.gross, 2)} {currency}
        </dd>
      </div>
    </dl>
  );
}

/** A version to read: what was sent cannot be changed any more (FR-INQ-12). */
export function QuotationContent({ content }: { content: Content }) {
  const t = useT();
  const decimal = useDecimal();
  const { currency, lines } = content;
  const items = new Map(itemsOf(lines).map((item) => [item.id, item]));
  const rows = lines.flatMap((line, index) =>
    line.prices.map((price, n) => ({
      ...{ line, price, key: price.id, place: index + 1 },
      span: n === 0 ? line.prices.length : 0,
    })),
  );
  const costs = rows.some(({ price }) => "unit_cost" in price);
  const facts: [string, string | null | undefined][] = [
    [t("quotation.validUntil"), content.valid_until],
    [t("inquiry.contact"), content.contact_name],
    [
      t("vendor.paymentDays"),
      content.payment_days == null
        ? null
        : `${content.payment_days} ${t("days")} · ${t(`vendor.paymentFrom.${content.payment_from}`)}`,
    ],
    [t("quotation.delivery"), content.delivery],
    [t("customer.language"), t(`customer.language.${content.language}`)],
    [t("quotation.notes"), content.notes],
    ...(content.reject_reason
      ? [[t("quotation.rejectReason"), content.reject_reason] as [string, string]]
      : []),
  ];
  type Row = (typeof rows)[number];
  const first = ({ span }: Row) => ({ rowSpan: span });
  return (
    <div className="quotation-content">
      <Descriptions
        column={2}
        items={facts.map(([label, value]) => ({
          key: label,
          label,
          children: <span className="interactions__text">{value ?? "–"}</span>,
        }))}
      />
      <Table<Row>
        size="small"
        pagination={false}
        dataSource={rows}
        rowClassName={({ price }) => (price.chosen ? "quotation-chosen" : "")}
        columns={[
          { title: "#", dataIndex: "place", onCell: first },
          {
            title: t("inquiry.requirement"),
            onCell: first,
            render: (_, { line }) => (
              <>
                <div className="interactions__text">{line.description}</div>
                {line.item_id && <ItemLinks item={items.get(line.item_id)!} />}
              </>
            ),
          },
          {
            title: t("item.bomQuantity"),
            align: "right",
            render: (_, { line, price }) => (
              <>
                {decimal(price.quantity)} {line.unit_name}
                {price.chosen && ` ✓ ${t("quotation.chosen")}`}
              </>
            ),
          },
          {
            title: t("quotation.unitPrice"),
            align: "right",
            render: (_, { price }) => (price.price == null ? "–" : decimal(price.price, 2)),
          },
          ...(lines.some((line) => Number(line.discount))
            ? [
                {
                  title: t("quotation.lineDiscount"),
                  align: "right" as const,
                  render: (_: unknown, { line }: Row) =>
                    Number(line.discount) ? `${line.discount} %` : "–",
                },
              ]
            : []),
          {
            title: `${t("quotation.amount")} (${currency})`,
            align: "right",
            render: (_, { price }) => (price.amount == null ? "–" : decimal(price.amount, 2)),
          },
          ...(costs
            ? [
                {
                  title: `${t("cost.perPiece")} (THB)`,
                  align: "right" as const,
                  render: (_: unknown, { price }: Row) =>
                    price.unit_cost == null
                      ? "–"
                      : `${price.cost_complete && !price.without_routing ? "" : "≥ "}${decimal(price.unit_cost, 2)}`,
                },
                {
                  title: t("quotation.marginName"),
                  align: "right" as const,
                  render: (_: unknown, { price }: Row) =>
                    price.margin == null ? "–" : `${price.margin} %`,
                },
              ]
            : []),
        ]}
      />
      <QuotationTotals
        totals={content.totals}
        currency={currency}
        discount={content.discount}
        taxRate={content.tax_rate}
        without={t("quotation.noTotalYet")}
      />
    </div>
  );
}
