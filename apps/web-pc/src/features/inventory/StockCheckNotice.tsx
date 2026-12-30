import { call, type components } from "@mrp/api-client";
import { useDecimal, useMoment } from "@mrp/ui";
import { useQuery } from "@tanstack/react-query";
import { Alert } from "antd";
import { Link } from "react-router";

import { useT, type TextKey } from "../../i18n";
import { useCompany } from "../../layout/company";
import { STOCK } from "./fields";

type Difference = components["schemas"]["CheckDifference"];
const PAGES = {
  lot: "lots",
  customer_order: "customer-orders",
  purchase_order: "purchase-orders",
  manufacturing_order: "manufacturing-orders",
  shipment: "shipments",
} satisfies Record<Difference["record_kind"], string>;

/** FR-INV-23: for administrators, when the check of last night has found differences. */
export function StockCheckNotice() {
  const t = useT();
  const moment = useMoment();
  const decimal = useDecimal();
  const { api, company, key, path } = useCompany();
  const { data } = useQuery({
    queryKey: key(STOCK, "check"),
    queryFn: () => call(api.GET("/api/v1/stock-check")),
    enabled: company.role.is_administrator,
  });
  if (!data?.found || !data.checked_at) return null;
  return (
    <Alert
      type="warning"
      showIcon
      style={{ marginBottom: 16 }}
      message={t("stockCheck.found", { n: data.found, at: moment(data.checked_at) })}
      description={
        <>
          {t("stockCheck.text")}
          <ul>
            {data.differences.map((one, index) => (
              <li key={index}>
                <Link to={path(`/${PAGES[one.record_kind]}/${one.record_id}`)}>{one.name}</Link>:{" "}
                {t(`stockCheck.${one.check}` as TextKey)}
                {one.expected != null &&
                  one.found != null &&
                  ` (${t("stockCheck.values", {
                    expected: one.check === "purchase_day" ? one.expected : decimal(one.expected),
                    found: one.check === "purchase_day" ? one.found : decimal(one.found),
                  })})`}
              </li>
            ))}
          </ul>
        </>
      }
    />
  );
}
