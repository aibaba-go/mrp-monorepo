import { Form, Input } from "antd";
import { Link } from "react-router";

import { RecordField } from "../../components/fields";
import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import type { Bom, Routing } from "./fields";
import { useFindItems } from "./queries";

interface Product {
  id: string;
  code: string;
  name: string;
}

/** Product, name and number; the product of an existing one never changes. */
export function HeadFields(props: {
  base?: Bom | Routing;
  product?: Product;
  onProduct: (product: Product) => void;
}) {
  const { base, product } = props;
  const t = useT();
  const { key, path } = useCompany();
  const findItems = useFindItems("made");
  return (
    <div className="record-form__columns">
      {base ? (
        <Form.Item label={t("recipe.product")}>
          <Link to={path(`/items/${base.item_id}`)}>
            {base.item_code} {base.item_name}
          </Link>
        </Form.Item>
      ) : (
        <RecordField
          name="item_id"
          label={t("recipe.product")}
          queryKey={key("items", "made")}
          find={findItems}
          record={product}
          onChosen={props.onProduct}
        />
      )}
      <Form.Item name="name" label={t("name")} extra={t("recipe.name.hint")}>
        <Input
          autoComplete="off"
          maxLength={200}
          placeholder={base?.item_name ?? product?.name}
        />
      </Form.Item>
      <Form.Item
        name="code"
        label={t("item.code")}
        extra={base ? undefined : t("item.code.hint")}
        validateTrigger="onSubmit"
        rules={base && [{ required: true, whitespace: true, message: t("required") }]}
      >
        <Input autoComplete="off" maxLength={60} />
      </Form.Item>
    </div>
  );
}

export function NotesField() {
  const t = useT();
  return (
    <Form.Item name="notes" label={t("item.notes")}>
      <Input.TextArea autoSize={{ minRows: 2, maxRows: 12 }} maxLength={5000} />
    </Form.Item>
  );
}
