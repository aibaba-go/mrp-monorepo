import { StatusTag, useDecimal } from "@mrp/ui";
import { Input, Table } from "antd";

import { isDecimal, plainNumber } from "../../components/quantities";
import { useT } from "../../i18n";
import type { ShipmentLine, ShippableLine } from "./fields";

/** Quantities by line and lot; those that are not in it stay here. */
export type Picked = Record<string, string>;

type Key = Pick<ShippableLine, "order_line_id" | "lot_id">;
const keyOf = ({ order_line_id, lot_id }: Key) => `${order_line_id} ${lot_id ?? ""}`;

/** Everything that is there. */
export const chosenOf = (lines: ShippableLine[]): Picked =>
  Object.fromEntries(
    lines.filter(({ is_there }) => is_there).map((line) => [keyOf(line), line.quantity]),
  );

export const pickedOf = (lines: ShipmentLine[]): Picked =>
  Object.fromEntries(
    lines.flatMap(({ order_line_id, lot_id, quantity }) =>
      order_line_id ? [[keyOf({ order_line_id, lot_id }), quantity]] : [],
    ),
  );

/** As the server takes them; nothing while something is no quantity, or nothing is chosen. */
export function linesOf(lines: ShippableLine[], picked: Picked) {
  const chosen = lines.filter((line) => keyOf(line) in picked);
  const result = chosen.map((line) => ({
    order_line_id: line.order_line_id,
    lot_id: line.lot_id,
    quantity: plainNumber(picked[keyOf(line)]!),
  }));
  const fine = result.every(({ quantity }) => isDecimal(quantity) && Number(quantity) > 0);
  return fine && result.length > 0 ? result : undefined;
}

/** Which goods leave, and how many of them. */
export function LinePicker(props: {
  lines: ShippableLine[];
  picked: Picked;
  onChange: (picked: Picked) => void;
}) {
  const { lines, picked, onChange } = props;
  const t = useT();
  const decimal = useDecimal();
  const byKey = new Map(lines.map((line) => [keyOf(line), line]));
  return (
    <Table<ShippableLine>
      rowKey={keyOf}
      size="small"
      pagination={false}
      scroll={{ x: "max-content" }}
      dataSource={lines}
      locale={{ emptyText: t("shipment.nothing") }}
      rowSelection={{
        selectedRowKeys: Object.keys(picked).filter((one) => byKey.has(one)),
        onChange: (keys) =>
          onChange(
            Object.fromEntries(
              keys.map(String).map((one) => [one, picked[one] ?? byKey.get(one)!.quantity]),
            ),
          ),
        getCheckboxProps: (line) => ({
          disabled: false,
          "aria-label": t("requirements.choose", {
            name: `${line.description} ${line.lot_code ?? ""}`.trim(),
          }),
        }),
      }}
      columns={[
        {
          title: t("inquiry.requirement"),
          render: (_, line) => (
            <>
              {line.item_code && `${line.item_code} `}
              {line.description}
            </>
          ),
        },
        {
          title: t("lot"),
          render: (_, line) => (
            <>
              {line.lot_code ?? "–"}{" "}
              {!line.is_there && <StatusTag tone="warning">{t("shipment.notThere")}</StatusTag>}
            </>
          ),
        },
        { title: t("location"), render: (_, line) => line.location_code ?? "–" },
        {
          title: t("shipment.possible"),
          align: "right",
          render: (_, line) => `${decimal(line.quantity)} ${line.unit_name}`,
        },
        {
          title: t("shipment.quantity"),
          render: (_, line) => {
            const one = keyOf(line);
            return (
              <Input
                aria-label={`${t("shipment.quantity")}: ${line.description} ${line.lot_code ?? ""}`.trim()}
                className="shipment-quantity"
                autoComplete="off"
                inputMode="decimal"
                suffix={line.unit_name}
                disabled={!(one in picked)}
                value={picked[one] ?? ""}
                onChange={(event) => onChange({ ...picked, [one]: event.target.value })}
              />
            );
          },
        },
      ]}
    />
  );
}
