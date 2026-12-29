import { call, type components } from "@mrp/api-client";
import { DecimalField, useDecimal, useSend } from "@mrp/ui";
import { Checkbox, Form, Input } from "antd";
import { useState } from "react";

import { RecordField, WholeField } from "../../components/fields";
import { numberOrNull, textOrNull } from "../../components/partyValues";
import { RecordDialog } from "../../components/RecordDialog";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import type { Term, Vendor } from "./fields";

type Schemas = components["schemas"];

/** Empty fields are "". Item and vendor are chosen for a new term only. */
interface Values {
  other_id?: string;
  priority: string;
  price?: string;
  vendor_part_no: string;
  lead_time_days: string;
  min_quantity: string;
  vendor_unit: string;
  conversion: string;
  whole_units_only: boolean;
}

const valuesOf = (term: Term): Values => ({
  priority: String(term.priority),
  price: term.price ?? undefined,
  vendor_part_no: term.vendor_part_no ?? "",
  lead_time_days: String(term.lead_time_days ?? ""),
  min_quantity: term.min_quantity,
  vendor_unit: term.vendor_unit ?? "",
  conversion: term.vendor_unit ? term.conversion : "",
  whole_units_only: term.whole_units_only,
});

function clean(values: Values): Values {
  const own = values.vendor_unit?.trim() ?? "";
  return {
    ...(values.other_id && { other_id: values.other_id }),
    priority: String(Number(values.priority)),
    // not there for people who may not change it
    ...(values.price !== undefined && { price: values.price.trim() }),
    vendor_part_no: values.vendor_part_no?.trim() ?? "",
    lead_time_days: String(numberOrNull(values.lead_time_days) ?? ""),
    min_quantity: values.min_quantity?.trim() || "0",
    vendor_unit: own,
    // without a unit of the vendor there is nothing to convert
    conversion: own ? (values.conversion?.trim() ?? "") : "",
    whole_units_only: own !== "" && Boolean(values.whole_units_only),
  };
}

/** As the server takes them; only what `values` has. */
const bodyOf = (values: Partial<Values>) =>
  Object.fromEntries(
    Object.entries(values)
      .filter(([name]) => name !== "other_id")
      .map(([name, value]) => {
        if (name === "priority" || name === "lead_time_days")
          return [name, numberOrNull(value as string)];
        return [name, typeof value === "string" ? textOrNull(value) : value];
      }),
  );

/** PG-ITM-04: a purchase term on the page of an item, or of a vendor. */
export function TermDialog(props: {
  term?: Term;
  item?: { id: string; unit_name: string };
  vendor?: Vendor;
  onClose: () => void;
}) {
  const { term, item, vendor, onClose } = props;
  const t = useT();
  const decimal = useDecimal();
  const { api, can, key } = useCompany();
  const send = useSend(key("purchase-terms"));
  const itemId = term?.item_id ?? item?.id;
  const [chosenItem, setItem] = useState(item);
  const [chosenVendor, setVendor] = useState<{ currency: string } | undefined>(vendor);

  const findVendors = async (q?: string) => {
    const query = { q, sort: "name", page_size: 50 };
    return (await call(api.GET("/api/v1/vendors", { params: { query } }))).items;
  };
  const findItems = async (q?: string) => {
    const query = { q, sort: "name", page_size: 50, source: "purchased" as const };
    return (await call(api.GET("/api/v1/items", { params: { query } }))).items;
  };
  const text = (value?: string) => value || "–";
  return (
    <RecordDialog<Term, Values>
      title={
        term
          ? `${t("term.edit")}: ${item ? term.vendor_name : `${term.item_code} ${term.item_name}`}`
          : t("term.new")
      }
      action={t("term.save")}
      record={term}
      initialValues={{ priority: "10" }}
      valuesOf={valuesOf}
      clean={clean}
      create={(values, id) => {
        const body = {
          ...bodyOf(values),
          item_id: item?.id ?? values.other_id,
          vendor_id: vendor?.id ?? values.other_id,
        } as unknown as Schemas["NewTerm"];
        const params = { header: { "idempotency-key": id } };
        return send(api.POST("/api/v1/purchase-terms", { params, body }));
      }}
      change={({ id, version }, changes) => {
        const params = { path: { term_id: id }, header: { "if-match": `"${version}"` } };
        const body = bodyOf(changes) as Schemas["TermChange"];
        return send(api.PATCH("/api/v1/purchase-terms/{term_id}", { params, body }));
      }}
      read={() =>
        call(
          api.GET("/api/v1/items/{item_id}/purchase-terms", {
            params: { path: { item_id: itemId! } },
          }),
        )
      }
      fields={{
        priority: { label: t("term.priority"), show: text },
        price: { label: t("term.price"), show: (price) => (price ? decimal(price, 2) : "–") },
        vendor_part_no: { label: t("term.partNo"), show: text },
        lead_time_days: { label: t("vendor.leadTime"), show: text },
        min_quantity: { label: t("term.minimum"), show: text },
        vendor_unit: { label: t("term.unit"), show: text },
        conversion: { label: t("term.conversion"), show: text },
        whole_units_only: { label: t("term.whole"), show: (on) => t(on ? "yes" : "no") },
      }}
      fieldOf={(name) => (name === "item_id" || name === "vendor_id" ? "other_id" : name)}
      onClose={onClose}
    >
      {!term &&
        (item ? (
          <RecordField
            name="other_id"
            label={t("vendor")}
            queryKey={key("vendors")}
            find={findVendors}
            onChosen={setVendor}
          />
        ) : (
          <RecordField
            name="other_id"
            label={t("log.kind.item")}
            queryKey={key("items", "purchased")}
            find={findItems}
            onChosen={setItem}
          />
        ))}
      <TermFields
        unit={term?.unit_name ?? chosenItem?.unit_name}
        currency={term?.currency ?? chosenVendor?.currency}
        costs={can("costs:update")}
      />
    </RecordDialog>
  );
}

function TermFields(props: { unit?: string; currency?: string; costs: boolean }) {
  const { unit, currency } = props;
  const t = useT();
  const own = (Form.useWatch("vendor_unit") as string | undefined)?.trim();
  const counted = own || unit;
  return (
    <>
      {props.costs && (
        <DecimalField
          name="price"
          label={t("term.price")}
          unit={[currency, counted].filter(Boolean).join(" / ")}
          required
        />
      )}
      <Form.Item name="vendor_unit" label={t("term.unit")} extra={t("term.unit.hint")}>
        <Input autoComplete="off" maxLength={20} disabled={!props.costs} />
      </Form.Item>
      {own && (
        <>
          <DecimalField
            name="conversion"
            label={t("term.conversion.is", { unit: own })}
            unit={unit}
            decimals={8}
            required="positive"
            disabled={!props.costs}
          />
          <Form.Item name="whole_units_only" valuePropName="checked">
            <Checkbox>{t("term.whole")}</Checkbox>
          </Form.Item>
        </>
      )}
      <DecimalField name="min_quantity" label={t("term.minimum")} unit={counted} />
      <WholeField
        name="lead_time_days"
        label={t("vendor.leadTime")}
        extra={t("term.leadTime.hint")}
        most={999}
        unit={t("days")}
      />
      <Form.Item name="vendor_part_no" label={t("term.partNo")}>
        <Input autoComplete="off" maxLength={100} />
      </Form.Item>
      <WholeField
        name="priority"
        label={t("term.priority")}
        extra={t("term.priority.hint")}
        most={999}
        required
      />
    </>
  );
}
