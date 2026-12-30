import { useDecimal } from "@mrp/ui";
import { Typography } from "antd";

import { useT } from "../i18n";
import "./DocumentTotals.css";

interface Totals {
  lines_total: string;
  discount: string;
  tax: string;
  /** Freight and others, of a purchase. */
  fees?: string;
  gross: string;
}

/** What a sales document or a purchase order comes to. */
export function DocumentTotals(props: {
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
    ...(Number(totals.fees)
      ? [[t("purchase.fees"), decimal(totals.fees!, 2)] as [string, string]]
      : []),
  ];
  return (
    <dl className="document-totals">
      {rows.map(([name, value]) => (
        <div key={name}>
          <dt>{name}</dt>
          <dd>{value}</dd>
        </div>
      ))}
      <div className="document-totals__gross">
        <dt>{t("quotation.gross")}</dt>
        <dd>
          {decimal(totals.gross, 2)} {currency}
        </dd>
      </div>
    </dl>
  );
}
