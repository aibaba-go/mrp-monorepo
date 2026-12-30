import type { components } from "@mrp/api-client";

import { filled, textOrNull } from "../../components/partyValues";
import type { TextKey } from "../../i18n";

type Schemas = components["schemas"];
/** `deleted`: like other records; a shipment is canceled instead. */
export type Shipment = Schemas["ShipmentDetails"] & { deleted: boolean };
export type ShipmentInList = Schemas["ShipmentInList"];
export type ShipmentLine = Schemas["ShipmentLine"];
export type ShippableLine = Schemas["ShippableLine"];
export type Ready = Schemas["ReadyOrder"];

export const SHIPMENT_STATUSES: Record<ShipmentInList["status"], TextKey> = {
  new: "shipment.status.new",
  shipped: "shipment.status.shipped",
  delivered: "shipment.status.delivered",
  canceled: "shipment.status.canceled",
};
export const SHIPMENT_TONES = {
  new: "neutral",
  shipped: "warning",
  delivered: "success",
  canceled: "neutral",
} as const satisfies Record<ShipmentInList["status"], string>;

const TEXTS = ["code", "ship_on", "address", "tracking_no", "notes"] as const;

/** What the form of a shipment holds: empty fields are "". */
export type ShipmentValues = Record<(typeof TEXTS)[number], string>;

export const shipmentValues = (one: Shipment): ShipmentValues => filled(TEXTS, (name) => one[name]);

/** As the server takes them. */
export const cleanShipment = (values: Partial<ShipmentValues>): Record<string, unknown> =>
  Object.fromEntries(Object.entries(values).map(([name, value]) => [name, textOrNull(value)]));

export const SHIPMENT_FIELDS = {
  code: "vendor.code",
  ship_on: "shipment.shipOn",
  address: "order.shippingAddress",
  tracking_no: "shipment.tracking",
  notes: "shipment.notes",
} satisfies Record<keyof ShipmentValues, TextKey>;

/** For the action log. */
export const SHIPMENT_LOG_FIELDS: Record<string, TextKey> = {
  ...SHIPMENT_FIELDS,
  status: "status",
  order: "order",
  customer: "customer",
  lines: "order.goods",
  delivered_on: "shipment.deliveredOn",
  received_by: "shipment.receivedBy",
  delivery_note: "shipment.deliveryNote",
};
