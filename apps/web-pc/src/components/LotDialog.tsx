import { call, type components } from "@mrp/api-client";
import { DecimalField, FormDialog, QueryView, useDay, useDecimal, useSubmissionKey } from "@mrp/ui";
import { useQuery } from "@tanstack/react-query";
import { Form, Select, Typography } from "antd";

import { difference } from "../features/inventory/fields";
import { useT } from "../i18n";
import { useCompany } from "../layout/company";

interface Props {
  item: { id: string; name: string; unit: string };
  /** How many are not booked yet. */
  open: string;
  /** Books them and closes the dialog. */
  onChoose: (
    lot: { lot_id: string; quantity: string },
    submissionKey: (body: unknown) => string,
  ) => Promise<unknown>;
  onClose: () => void;
}

/** Chooses the lot whose goods a line of an order gets (BR-INV-007). */
export function LotDialog(props: Props) {
  const { item, onChoose, onClose } = props;
  const t = useT();
  const { api, key } = useCompany();
  const submissionKey = useSubmissionKey();
  const lots = useQuery({
    queryKey: key("stock", "lots", "free", item.id),
    queryFn: async () => {
      const query = {
        ...{ item_id: item.id, state: "bookable" as const },
        ...{ page_size: 200, sort: "expected_on" },
      };
      return (await call(api.GET("/api/v1/lots", { params: { query } }))).items;
    },
  });
  return (
    <QueryView query={lots}>
      {(found) => (
        <FormDialog<{ lot_id: string; quantity: string }>
          title={t("order.chooseLot.title", { name: item.name })}
          action={t("order.chooseLot.save")}
          submit={({ lot_id, quantity }) =>
            onChoose({ lot_id, quantity: quantity.trim() }, submissionKey)
          }
          onClose={onClose}
        >
          <LotFields {...props} lots={found} />
        </FormDialog>
      )}
    </QueryView>
  );
}

function LotFields(props: Props & { lots: components["schemas"]["LotSummary"][] }) {
  const { item, open, lots } = props;
  const t = useT();
  const decimal = useDecimal();
  const day = useDay();
  const form = Form.useFormInstance<{ quantity: string }>();
  if (lots.length === 0)
    return <Typography.Paragraph>{t("order.chooseLot.none")}</Typography.Paragraph>;
  return (
    <>
      <Form.Item
        name="lot_id"
        label={t("lot")}
        validateTrigger="onSubmit"
        rules={[{ required: true, message: t("required") }]}
      >
        <Select
          showSearch
          optionFilterProp="label"
          // as much as fits, which can still be changed
          onChange={(id: string) => {
            const free = lots.find((one) => one.id === id)!.free;
            const enough = !difference(free, open)?.startsWith("-");
            form.setFieldValue("quantity", enough ? open : free);
          }}
          options={lots.map((one) => ({
            value: one.id,
            label: t(one.expected_on ? "order.lot.expected" : "order.lot", {
              ...{ lot: one.code, place: one.location_code },
              day: one.expected_on ?? day(one.received_at),
              quantity: `${decimal(one.free)} ${item.unit}`,
            }),
          }))}
        />
      </Form.Item>
      <DecimalField
        name="quantity"
        label={t("stock.quantity")}
        unit={item.unit}
        required="positive"
      />
    </>
  );
}
