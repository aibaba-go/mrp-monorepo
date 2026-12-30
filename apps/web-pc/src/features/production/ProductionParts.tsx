import type { components } from "@mrp/api-client";
import {
  dayFromToday,
  DecimalField,
  ErrorAlert,
  FormDialog,
  QueryView,
  useDecimal,
  useDialog,
  useSubmit,
} from "@mrp/ui";
import { Alert, Button, Form, Input, Select, Space, Table, Typography } from "antd";
import { useState } from "react";
import { Link } from "react-router";

import { RecordSelect } from "../../components/fields";
import { LotDialog } from "../../components/LotDialog";
import { plainNumber } from "../../components/quantities";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { useLocations } from "../inventory";
import type { Production, ProductionPart } from "./fields";
import { useFindParts } from "./queries";

type Schemas = components["schemas"];
type Lot = ProductionPart["booked_lots"][number];

/** The parts of an order, and their goods (FR-MFG-07). */
export function ProductionParts(props: {
  order: Production;
  editable: boolean;
  /** Something was typed on the page and not saved. */
  unsaved: boolean;
  onAct: (action: "book" | "release" | "use", partId: string | null) => Promise<unknown>;
  onLot: (body: Schemas["LotChoice"]) => Promise<unknown>;
  onChange: () => void;
}) {
  const { order, editable, unsaved, onAct, onLot, onChange } = props;
  const t = useT();
  const { can, path } = useCompany();
  const decimal = useDecimal();
  const { dialog, open, close } = useDialog<ProductionPart>();
  const act = useSubmit(onAct);
  const { parts, status } = order;
  const isOpen = status === "new" || status === "in_progress";
  const blocked = {
    disabled: act.pending || unsaved,
    title: unsaved ? t("quotation.saveFirst") : undefined,
  };
  const lots = (found: Lot[], unit: string) =>
    found.map((one, index) => (
      <div key={index}>
        {decimal(one.quantity)} {unit} {t("order.booked.from")}{" "}
        {can("stock:read") ? (
          <Link to={path(`/lots/${one.lot_id}`)}>{one.lot_code}</Link>
        ) : (
          one.lot_code
        )}
        {one.expected_on && ` (${t("lot.expectedOn", { day: one.expected_on })})`}
      </div>
    ));
  const none = (found: Lot[], unit: string) => (found.length ? lots(found, unit) : "–");
  return (
    <section className="stock-section" aria-label={t("production.parts")}>
      <div className="stock-section__head">
        <Typography.Title level={2}>{t("production.parts")}</Typography.Title>
        <Space wrap>
          {editable && can("items:read") && (
            <Button {...blocked} onClick={onChange}>
              {t("production.changeParts")}
            </Button>
          )}
          {isOpen && can("stock:create") && parts.some(({ there }) => there !== "0") && (
            <Button {...blocked} onClick={() => void act.run("use", null)}>
              {t("production.useAll")}
            </Button>
          )}
          {editable && parts.some(({ missing }) => missing !== "0") && (
            <Button {...blocked} onClick={() => void act.run("book", null)}>
              {t("production.bookAll")}
            </Button>
          )}
        </Space>
      </div>
      <ErrorAlert error={act.error} />
      <Table<ProductionPart>
        rowKey="id"
        size="small"
        pagination={false}
        scroll={{ x: "max-content" }}
        dataSource={parts}
        locale={{ emptyText: t("production.noParts") }}
        columns={[
          {
            title: t("log.kind.item"),
            render: (_, part) =>
              can("items:read") ? (
                <Link to={path(`/items/${part.item_id}`)}>
                  {part.item_code} {part.item_name}
                </Link>
              ) : (
                `${part.item_code} ${part.item_name}`
              ),
          },
          {
            title: t("production.needed"),
            align: "right",
            render: (_, part) => `${decimal(part.quantity)} ${part.unit_name}`,
          },
          {
            title: t("production.used"),
            render: (_, part) => none(part.used_lots, part.unit_name),
          },
          {
            title: t("stock.booked"),
            render: (_, part) => none(part.booked_lots, part.unit_name),
          },
          {
            title: t("stock.missing"),
            align: "right",
            render: (_, part) =>
              part.missing === "0" || status === "canceled" ? "–" : decimal(part.missing),
          },
          ...(can("costs:read") && status !== "canceled"
            ? [
                {
                  title: `${t("production.cost")} (THB)`,
                  align: "right" as const,
                  render: (_: unknown, part: ProductionPart) => decimal(part.cost ?? "0", 2),
                },
              ]
            : []),
          ...(editable
            ? [
                {
                  title: t("actions"),
                  render: (_: unknown, part: ProductionPart) =>
                    part.is_stocked && (
                      <Space wrap size={4}>
                        {part.missing !== "0" && can("stock:read") && (
                          <Button
                            size="small"
                            {...blocked}
                            aria-label={`${t("order.chooseLot")}: ${part.item_name}`}
                            onClick={() => open(part)}
                          >
                            {t("order.chooseLot")}
                          </Button>
                        )}
                        {part.booked !== "0" && (
                          <Button
                            size="small"
                            {...blocked}
                            aria-label={`${t("order.release")}: ${part.item_name}`}
                            onClick={() => void act.run("release", part.id)}
                          >
                            {t("order.release")}
                          </Button>
                        )}
                      </Space>
                    ),
                },
              ]
            : []),
        ]}
      />
      {dialog && (
        <LotDialog
          item={{ id: dialog.item_id, name: dialog.item_name, unit: dialog.unit_name }}
          open={dialog.missing}
          onChoose={async (lot) => {
            await onLot({ part_id: dialog.id, ...lot });
            close();
          }}
          onClose={close}
        />
      )}
    </section>
  );
}

interface PartValues {
  parts: { id?: string; item_id?: string; quantity: string }[];
}

/** For this order only: its BOM stays as it is. */
export function PartsDialog(props: {
  order: Production;
  onSave: (parts: Schemas["PartToSave"][]) => Promise<unknown>;
  onClose: () => void;
}) {
  const { order, onSave, onClose } = props;
  const t = useT();
  const { key } = useCompany();
  const findParts = useFindParts();
  const [units, setUnits] = useState(
    () => new Map(order.parts.map((part) => [part.item_id, part.unit_name])),
  );
  const nameOf = (index: number) => t("production.part.n", { n: index + 1 });
  return (
    <FormDialog<PartValues>
      title={t("production.changeParts.title", { name: order.code })}
      action={t("production.changeParts.save")}
      initialValues={{
        parts: order.parts.map(({ id, item_id, quantity }) => ({ id, item_id, quantity })),
      }}
      submit={({ parts = [] }) =>
        onSave(
          parts.map(({ id, item_id, quantity }) => ({
            id: id ?? null,
            item_id: item_id!,
            quantity: plainNumber(quantity),
          })),
        )
      }
      onClose={onClose}
    >
      <Typography.Paragraph type="secondary">
        {t("production.changeParts.text")}
      </Typography.Paragraph>
      <Form.List name="parts">
        {(fields, { add, remove }) => (
          <>
            {fields.map(({ key: row, name: index }) => {
              const known = order.parts[index];
              return (
                <fieldset key={row} className="production-part">
                  <legend>{nameOf(index)}</legend>
                  <Form.Item name={[index, "id"]} hidden>
                    <Input />
                  </Form.Item>
                  <Form.Item
                    name={[index, "item_id"]}
                    label={t("log.kind.item")}
                    validateTrigger="onSubmit"
                    rules={[{ required: true, message: t("required") }]}
                  >
                    <RecordSelect
                      queryKey={key("items", "any")}
                      find={findParts}
                      record={
                        known && { id: known.item_id, code: known.item_code, name: known.item_name }
                      }
                      onChosen={({ id, unit_name }) =>
                        setUnits((before) => new Map([...before, [id, unit_name]]))
                      }
                    />
                  </Form.Item>
                  <Form.Item noStyle dependencies={[["parts", index, "item_id"]]}>
                    {({ getFieldValue }) => (
                      <DecimalField
                        name={[index, "quantity"]}
                        label={t("production.needed")}
                        unit={units.get(getFieldValue(["parts", index, "item_id"]) as string)}
                        required="positive"
                      />
                    )}
                  </Form.Item>
                  <Button size="small" onClick={() => remove(index)}>
                    {t("production.removePart", { n: index + 1 })}
                  </Button>
                </fieldset>
              );
            })}
            <Button type="dashed" onClick={() => add({ quantity: "" })}>
              {t("production.addPart")}
            </Button>
          </>
        )}
      </Form.List>
    </FormDialog>
  );
}

interface FinishValues {
  quantity: string;
  location_id?: string;
  finished_on: string;
}

/** How many were really made; parts that are missing are named (FR-MFG-09, 18). */
export function FinishDialog(props: {
  order: Production;
  onFinish: (body: Schemas["Finish"]) => Promise<unknown>;
  onClose: () => void;
}) {
  const { order, onFinish, onClose } = props;
  const t = useT();
  const decimal = useDecimal();
  const places = useLocations();
  const lacking = order.parts.flatMap((part) => {
    const coming = part.booked_lots.some(({ expected_on }) => expected_on);
    if (!part.is_stocked || (part.missing === "0" && !coming)) return [];
    return [`${part.item_code} ${part.item_name}`];
  });
  return (
    <QueryView query={places}>
      {(found) => (
        <FormDialog<FinishValues>
          title={t("production.finish.title", { name: order.code })}
          action={t("production.finish")}
          initialValues={{
            quantity: order.quantity,
            location_id: found.length === 1 ? found[0]!.id : undefined,
            finished_on: dayFromToday(),
          }}
          submit={(values) =>
            onFinish({
              quantity: plainNumber(values.quantity),
              location_id: values.location_id!,
              finished_on: values.finished_on || null,
            })
          }
          onClose={onClose}
        >
          {lacking.length > 0 && (
            <Alert
              type="warning"
              showIcon
              style={{ marginBottom: 16 }}
              message={t("production.finish.lacking", { names: lacking.join(", ") })}
              description={t("production.finish.lacking.text")}
            />
          )}
          <DecimalField
            name="quantity"
            label={t("production.finish.quantity")}
            unit={order.unit_name}
            required="positive"
            extra={t("production.finish.planned", {
              quantity: `${decimal(order.quantity)} ${order.unit_name}`,
            })}
          />
          <Form.Item
            name="location_id"
            label={t("location")}
            validateTrigger="onSubmit"
            rules={[{ required: true, message: t("required") }]}
          >
            <Select
              showSearch
              optionFilterProp="label"
              options={found.map(({ id, code }) => ({ value: id, label: code }))}
            />
          </Form.Item>
          <Form.Item name="finished_on" label={t("production.finish.day")}>
            <Input type="date" min="2000-01-01" max={dayFromToday()} />
          </Form.Item>
        </FormDialog>
      )}
    </QueryView>
  );
}
