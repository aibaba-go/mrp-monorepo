import { ApiError, call, type components } from "@mrp/api-client";
import {
  dayFromToday,
  DecimalField,
  FormDialog,
  QueryView,
  useDecimal,
  useSend,
  useSubmissionKey,
} from "@mrp/ui";
import { useQuery } from "@tanstack/react-query";
import { Alert, Checkbox, Form, Input, Select, Typography } from "antd";
import { useEffect, useState } from "react";

import { RecordField } from "../../components/fields";
import { textOrNull } from "../../components/partyValues";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import {
  CURRENCY,
  difference,
  OFF_KINDS,
  STOCK,
  useLocations,
  type Location,
  type Lot,
  type LotRow,
} from "./fields";

type Schemas = components["schemas"];
interface StockItem {
  id: string;
  code: string;
  name: string;
  unit_name: string;
}

function LocationField(props: { places: Location[]; label: string; onChange?: () => void }) {
  const t = useT();
  return (
    <Form.Item
      name="location_id"
      label={props.label}
      validateTrigger="onSubmit"
      rules={[{ required: true, message: t("required") }]}
    >
      <Select
        showSearch
        optionFilterProp="label"
        onChange={props.onChange}
        options={props.places.map(({ id, code, notes }) => ({
          value: id,
          label: notes ? `${code} – ${notes}` : code,
        }))}
      />
    </Form.Item>
  );
}

function NoteField(props: { name: string; label: string; required?: boolean }) {
  const t = useT();
  return (
    <Form.Item
      name={props.name}
      label={props.label}
      validateTrigger="onSubmit"
      rules={
        props.required ? [{ required: true, whitespace: true, message: t("required") }] : undefined
      }
    >
      <Input.TextArea autoSize={{ minRows: 2, maxRows: 6 }} maxLength={500} />
    </Form.Item>
  );
}

function CostField({ unit }: { unit?: string }) {
  const t = useT();
  return (
    <DecimalField
      name="unit_cost"
      label={t("lot.cost")}
      extra={t("lot.cost.hint")}
      unit={unit ? `${CURRENCY} / ${unit}` : CURRENCY}
      decimals={6}
    />
  );
}

interface NewValues {
  item_id: string;
  location_id: string;
  quantity: string;
  unit_cost?: string;
  received_on?: string;
  notes?: string;
}

/** Goods that were there before the system, or were found (FR-INV-03). */
export function NewLotDialog({ item, onClose }: { item?: StockItem; onClose: () => void }) {
  const t = useT();
  const { api, can, key } = useCompany();
  const send = useSend(key(STOCK));
  const submissionKey = useSubmissionKey();
  const places = useLocations();
  const [chosen, setChosen] = useState(item);
  const find = async (q?: string) => {
    const kept = { state: "active", is_stocked: true } as const;
    const query = { q, sort: "name", page_size: 50, ...kept };
    return (await call(api.GET("/api/v1/items", { params: { query } }))).items;
  };
  return (
    <QueryView query={places}>
      {(rows) => (
        <FormDialog<NewValues>
          title={t("lot.new")}
          action={t("lot.save")}
          initialValues={{
            item_id: item?.id,
            // the only one there is needs no choice
            location_id: rows.length === 1 ? rows[0]!.id : undefined,
            received_on: dayFromToday(),
          }}
          submit={async (values) => {
            const body: Schemas["NewLot"] = {
              item_id: values.item_id,
              location_id: values.location_id,
              quantity: values.quantity.trim(),
              unit_cost: textOrNull(values.unit_cost),
              received_on: textOrNull(values.received_on),
              notes: textOrNull(values.notes),
            };
            const params = { header: { "idempotency-key": submissionKey(body) } };
            await send(api.POST("/api/v1/lots", { params, body }));
            onClose();
          }}
          onClose={onClose}
        >
          {!item && (
            <RecordField
              name="item_id"
              label={t("log.kind.item")}
              queryKey={key("items", "stocked")}
              find={find}
              onChosen={setChosen}
            />
          )}
          <DecimalField
            name="quantity"
            label={t("stock.quantity")}
            unit={chosen?.unit_name}
            required="positive"
          />
          <LocationField places={rows} label={t("location")} />
          {can("costs:update") && <CostField unit={chosen?.unit_name} />}
          <Form.Item name="received_on" label={t("lot.received")}>
            <Input type="date" min="1900-01-01" max={dayFromToday()} />
          </Form.Item>
          <NoteField name="notes" label={t("item.notes")} />
        </FormDialog>
      )}
    </QueryView>
  );
}

/** FR-INV-07. `onMoved` gets the lot that is at the new place then. */
export function MoveDialog(props: {
  lot: LotRow;
  onMoved: (lot: Lot) => void;
  onClose: () => void;
}) {
  const { lot } = props;
  const t = useT();
  const decimal = useDecimal();
  const { api, key } = useCompany();
  const send = useSend(key(STOCK));
  const submissionKey = useSubmissionKey();
  const places = useLocations();
  return (
    <QueryView query={places}>
      {(rows) => (
        <FormDialog<{ quantity: string; location_id: string }>
          title={t("lot.move.title", { name: `${lot.code} ${lot.item_name}` })}
          action={t("lot.move")}
          initialValues={{ quantity: lot.remaining }}
          submit={async ({ quantity, location_id }) => {
            const body = { quantity: quantity.trim(), location_id };
            const params = {
              path: { lot_id: lot.id },
              header: { "idempotency-key": submissionKey(body) },
            };
            const moved = await send(api.POST("/api/v1/lots/{lot_id}/move", { params, body }));
            props.onClose();
            props.onMoved(moved);
          }}
          onClose={props.onClose}
        >
          <Typography.Paragraph>
            {t("lot.move.text", {
              quantity: `${decimal(lot.remaining)} ${lot.unit_name}`,
              place: lot.location_code,
            })}
            {lot.booked !== "0" &&
              ` ${t("lot.move.booked", { quantity: `${decimal(lot.booked)} ${lot.unit_name}` })}`}
          </Typography.Paragraph>
          <LocationField
            places={rows.filter(({ id }) => id !== lot.location_id)}
            label={t("lot.move.to")}
          />
          <DecimalField
            name="quantity"
            label={t("stock.quantity")}
            unit={lot.unit_name}
            required="positive"
          />
        </FormDialog>
      )}
    </QueryView>
  );
}

type Kind = Schemas["NewWriteOff"]["kind"];

/** FR-INV-08 */
export function WriteOffDialog({ lot, onClose }: { lot: LotRow; onClose: () => void }) {
  const t = useT();
  const decimal = useDecimal();
  const { api, key } = useCompany();
  const send = useSend(key(STOCK));
  const submissionKey = useSubmissionKey();
  const [kind, setKind] = useState<Kind>("damaged");
  return (
    <FormDialog<{ quantity: string; kind: Kind; note?: string }>
      title={t("off.new.title", { name: `${lot.code} ${lot.item_name}` })}
      action={t("off.new")}
      initialValues={{ kind }}
      submit={async (values) => {
        const body = {
          lot_id: lot.id,
          quantity: values.quantity.trim(),
          kind: values.kind,
          note: textOrNull(values.note),
        };
        const params = { header: { "idempotency-key": submissionKey(body) } };
        await send(api.POST("/api/v1/write-offs", { params, body }));
        onClose();
      }}
      onClose={onClose}
    >
      <Typography.Paragraph>
        {t("off.new.text", { quantity: `${decimal(lot.free)} ${lot.unit_name}` })}
      </Typography.Paragraph>
      <DecimalField
        name="quantity"
        label={t("stock.quantity")}
        unit={lot.unit_name}
        required="positive"
      />
      <Form.Item name="kind" label={t("off.kind")}>
        <Select
          onChange={setKind}
          options={Object.entries(OFF_KINDS)
            .filter(([value]) => value !== "count") // made by counting only
            .map(([value, text]) => ({ value: value as Kind, label: t(text) }))}
        />
      </Form.Item>
      <NoteField name="note" label={t("off.note")} required={kind === "other"} />
    </FormDialog>
  );
}

interface CountValues {
  location_id: string;
  counted: string;
  unit_cost?: string;
  note?: string;
  also_booked?: boolean;
}

/** FR-INV-09: what is really there, and what that changes, before it is saved. */
export function CountDialog(props: { item: StockItem; locationId?: string; onClose: () => void }) {
  const { item, onClose } = props;
  const t = useT();
  const places = useLocations();
  return (
    <QueryView query={places}>
      {(rows) => (
        <CountForm
          item={item}
          places={rows}
          first={props.locationId ?? (rows.length === 1 ? rows[0]!.id : undefined)}
          title={t("count.title", { name: `${item.code} ${item.name}` })}
          onClose={onClose}
        />
      )}
    </QueryView>
  );
}

function CountForm(props: {
  item: StockItem;
  places: Location[];
  first?: string;
  title: string;
  onClose: () => void;
}) {
  const { item, places, onClose } = props;
  const t = useT();
  const { api, key } = useCompany();
  const send = useSend(key(STOCK));
  const submissionKey = useSubmissionKey();
  const [place, setPlace] = useState(props.first);
  // The server has said that orders would lose goods: then somebody has to want that.
  const [refused, setRefused] = useState<string>();
  const present = useQuery({
    queryKey: key(STOCK, "present", item.id, place ?? ""),
    queryFn: async () => {
      const query = { item_id: item.id, location_id: place, also_empty: true };
      const { items } = await call(api.GET("/api/v1/stock", { params: { query } }));
      return items[0]?.on_hand ?? "0";
    },
    enabled: place !== undefined,
  });
  // Only what was read since the dialog was opened: the server refuses anything older.
  const onHand = present.isFetchedAfterMount ? present.data : undefined;
  return (
    <FormDialog<CountValues>
      title={props.title}
      action={t("count.save")}
      initialValues={{ location_id: props.first }}
      submit={async (values) => {
        if (onHand === undefined) {
          // Not known yet, or could not be read: says why, or shows the difference before saving.
          await present.refetch({ throwOnError: true });
          return;
        }
        const body = {
          item_id: item.id,
          location_id: values.location_id,
          on_hand: onHand,
          counted: values.counted.trim(),
          unit_cost: textOrNull(values.unit_cost),
          note: textOrNull(values.note),
          also_booked: Boolean(values.also_booked) && refused === whatOf(values),
        };
        const params = { header: { "idempotency-key": submissionKey(body) } };
        try {
          await send(api.POST("/api/v1/stock-counts", { params, body }));
        } catch (error) {
          if (error instanceof ApiError && error.code === "stock_is_booked")
            setRefused(whatOf(values));
          throw error;
        }
        onClose();
      }}
      onClose={onClose}
    >
      <CountFields item={item} places={places} onHand={onHand} onPlace={setPlace} />
      <AlsoBooked refused={refused} />
    </FormDialog>
  );
}

/** What somebody agrees to is about this place and quantity only: others touch other orders. */
const whatOf = (values: Partial<CountValues>) =>
  JSON.stringify([values.location_id, values.counted?.trim()]);

function AlsoBooked({ refused }: { refused?: string }) {
  const t = useT();
  const form = Form.useFormInstance<CountValues>();
  const location_id = Form.useWatch("location_id", form);
  const counted = Form.useWatch("counted", form);
  const asks = refused !== undefined && refused === whatOf({ location_id, counted });
  useEffect(() => {
    if (!asks) form.setFieldValue("also_booked", false);
  }, [asks, form]);
  if (!asks) return null;
  return (
    <Form.Item name="also_booked" valuePropName="checked">
      <Checkbox>{t("count.alsoBooked")}</Checkbox>
    </Form.Item>
  );
}

function CountFields(props: {
  item: StockItem;
  places: Location[];
  onHand?: string;
  onPlace: (id: string) => void;
}) {
  const { item, onHand } = props;
  const t = useT();
  const decimal = useDecimal();
  const { can } = useCompany();
  const form = Form.useFormInstance<CountValues>();
  const counted = Form.useWatch("counted", form);
  const more = difference(counted, onHand);
  const amount = (text: string) => `${decimal(text)} ${item.unit_name}`;
  return (
    <>
      <LocationField
        places={props.places}
        label={t("location")}
        onChange={() => props.onPlace(form.getFieldValue("location_id") as string)}
      />
      <Typography.Paragraph>
        {t("count.onHand")}: <strong>{onHand === undefined ? "–" : amount(onHand)}</strong>
      </Typography.Paragraph>
      <DecimalField name="counted" label={t("count.counted")} unit={item.unit_name} required />
      <div role="status">
        {more !== undefined && (
          <Alert
            type={more === "0" ? "success" : "warning"}
            style={{ marginBottom: 16 }}
            message={
              more === "0"
                ? t("count.same")
                : more.startsWith("-")
                  ? t("count.less", { quantity: amount(more.slice(1)) })
                  : t("count.more", { quantity: amount(more) })
            }
          />
        )}
      </div>
      {more !== undefined && more !== "0" && !more.startsWith("-") && can("costs:update") && (
        <CostField unit={item.unit_name} />
      )}
      <NoteField name="note" label={t("off.note")} />
    </>
  );
}
