import type { components } from "@mrp/api-client";
import { dayFromToday, FormDialog, QueryView, StatusTag, useDay, useDecimal } from "@mrp/ui";
import { Button, Form, Input, Select, Table, Typography } from "antd";
import { Link } from "react-router";

import { isDecimal, plainNumber } from "../../components/quantities";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { useLocations } from "../inventory";
import type { Purchase, PurchaseLine } from "./orderFields";

const unitOf = (line: PurchaseLine) => line.vendor_unit ?? line.unit_name;

/** What has come and what is still to come (FR-PUR-05, 06, 13). */
export function PurchaseGoods(props: {
  order: Purchase;
  mayClose: boolean;
  /** Something was typed on the page and not saved. */
  unsaved: boolean;
  busy: boolean;
  onReceive: () => void;
  onUndo: (line: PurchaseLine) => void;
  onClose: (line: PurchaseLine) => void;
}) {
  const { order, mayClose, unsaved, busy, onReceive, onUndo, onClose } = props;
  const t = useT();
  const { can, path } = useCompany();
  const decimal = useDecimal();
  const day = useDay();
  const today = dayFromToday();
  const blocked = {
    disabled: busy || unsaved,
    title: unsaved ? t("quotation.saveFirst") : undefined,
  };
  const some = order.lines.some((line) => line.received_at != null);
  const mayUndo = can("stock:delete");
  return (
    <section className="stock-section" aria-label={t("order.goods")}>
      <div className="stock-section__head">
        <Typography.Title level={2}>{t("order.goods")}</Typography.Title>
        {order.status === "ordered" && can("stock:create") && (
          <Button type="primary" {...blocked} onClick={onReceive}>
            {t("purchase.receive")}
          </Button>
        )}
      </div>
      <Table<PurchaseLine>
        rowKey="id"
        size="small"
        pagination={false}
        scroll={{ x: "max-content" }}
        dataSource={order.lines}
        columns={[
          {
            title: t("inquiry.requirement"),
            render: (_, line) => (
              <>
                {line.item_id && can("items:read") ? (
                  <Link to={path(`/items/${line.item_id}`)}>
                    {line.item_code} {line.item_name}
                  </Link>
                ) : (
                  line.description
                )}
                {line.vendor_part_no && ` (${line.vendor_part_no})`}
              </>
            ),
          },
          {
            title: t("stock.quantity"),
            align: "right",
            render: (_, line) =>
              `${decimal(line.quantity)} ${unitOf(line)}` +
              (line.vendor_unit ? ` = ${decimal(line.pieces)} ${line.unit_name}` : ""),
          },
          {
            title: t("customer.status"),
            render: (_, line) => {
              if (line.received_at)
                return (
                  <StatusTag tone="success">
                    {t("purchase.receivedOn", { day: day(line.received_at) })}
                  </StatusTag>
                );
              const wanted = line.expected_on ?? order.expected_on;
              const late = wanted != null && wanted < today;
              return (
                <StatusTag tone={late ? "warning" : "neutral"}>
                  {t(late ? "purchase.late" : "purchase.expected", { day: wanted ?? "–" })}
                </StatusTag>
              );
            },
          },
          {
            title: t("lot"),
            render: (_, line) =>
              line.lot_id && can("stock:read") ? (
                <Link to={path(`/lots/${line.lot_id}`)}>{t("purchase.lot")}</Link>
              ) : (
                "–"
              ),
          },
          ...(mayUndo || mayClose
            ? [
                {
                  title: t("actions"),
                  render: (_: unknown, line: PurchaseLine) => {
                    if (line.received_at)
                      return (
                        mayUndo && (
                          <Button
                            size="small"
                            {...blocked}
                            aria-label={`${t("purchase.undo")}: ${line.description}`}
                            onClick={() => onUndo(line)}
                          >
                            {t("purchase.undo")}
                          </Button>
                        )
                      );
                    return (
                      mayClose &&
                      some &&
                      order.status === "ordered" && (
                        <Button
                          size="small"
                          {...blocked}
                          aria-label={`${t("purchase.close")}: ${line.description}`}
                          onClick={() => onClose(line)}
                        >
                          {t("purchase.close")}
                        </Button>
                      )
                    );
                  },
                },
              ]
            : []),
        ]}
      />
    </section>
  );
}

interface ReceiptValues {
  received_on: string;
  lines: { quantity: string; location_id?: string }[];
}

/** PG-PUR-03: what has arrived, filled in with all that is still open. */
export function ReceiveDialog(props: {
  order: Purchase;
  onReceive: (body: components["schemas"]["Receipt"]) => Promise<unknown>;
  onClose: () => void;
}) {
  const { order, onReceive, onClose } = props;
  const t = useT();
  const decimal = useDecimal();
  const places = useLocations();
  const lines = order.lines.filter((line) => line.received_at == null);
  return (
    <QueryView query={places}>
      {(found) => {
        const first = found.length === 1 ? found[0]!.id : undefined;
        return (
          <FormDialog<ReceiptValues>
            title={t("purchase.receive.title", { name: order.code })}
            action={t("purchase.receive")}
            initialValues={{
              received_on: dayFromToday(),
              lines: lines.map(({ quantity, is_stocked }) => ({
                quantity,
                location_id: is_stocked ? first : undefined,
              })),
            }}
            submit={(values) =>
              onReceive({
                received_on: values.received_on || null,
                lines: lines.flatMap((line, n) => {
                  const { quantity, location_id } = values.lines[n]!;
                  const came = plainNumber(quantity);
                  return came === "" || Number(came) === 0
                    ? []
                    : [{ line_id: line.id, quantity: came, location_id: location_id ?? null }];
                }),
              })
            }
            onClose={onClose}
          >
            <Form.Item name="received_on" label={t("lot.received")}>
              <Input type="date" min="1900-01-01" max={dayFromToday()} />
            </Form.Item>
            <Typography.Paragraph type="secondary">
              {t("purchase.receive.hint")}
            </Typography.Paragraph>
            {lines.map((line, n) => (
              <fieldset key={line.id} className="address">
                <legend>{line.description}</legend>
                <div className="address__fields">
                  <Form.Item
                    name={["lines", n, "quantity"]}
                    label={t("purchase.arrived", {
                      quantity: `${decimal(line.quantity)} ${unitOf(line)}`,
                    })}
                    validateTrigger="onSubmit"
                    rules={[
                      {
                        validator: (_, text?: string) =>
                          !text?.trim() || isDecimal(text)
                            ? Promise.resolve()
                            : Promise.reject(new Error(t("purchase.arrived.wrong"))),
                      },
                    ]}
                  >
                    <Input autoComplete="off" inputMode="decimal" suffix={unitOf(line)} />
                  </Form.Item>
                  {line.is_stocked && (
                    <Form.Item
                      name={["lines", n, "location_id"]}
                      label={t("location")}
                      validateTrigger="onSubmit"
                      dependencies={[["lines", n, "quantity"]]}
                      rules={[
                        ({ getFieldValue }) => ({
                          validator: (_, chosen?: string) =>
                            chosen || !Number(getFieldValue(["lines", n, "quantity"]))
                              ? Promise.resolve()
                              : Promise.reject(new Error(t("required"))),
                        }),
                      ]}
                    >
                      <Select
                        showSearch
                        optionFilterProp="label"
                        options={found.map(({ id, code }) => ({ value: id, label: code }))}
                      />
                    </Form.Item>
                  )}
                </div>
              </fieldset>
            ))}
          </FormDialog>
        );
      }}
    </QueryView>
  );
}
