import { Form, Input } from "antd";
import type { ReactNode } from "react";

import { useUiT } from "../i18n/messages";

/** A quantity or price. It stays a text from the server to the field and back, so that nothing is
 * rounded (STD-006 §3). */
export function DecimalField(props: {
  name: string | (string | number)[];
  /** Read out only, where the place of the field says what it is. */
  hideLabel?: boolean;
  label: string;
  unit?: string;
  decimals?: number;
  /** Not empty, and more than 0. */
  required?: boolean;
  extra?: ReactNode;
  disabled?: boolean;
}) {
  const { name, label, hideLabel, unit, decimals = 4, required, extra } = props;
  const t = useUiT();
  const number = new RegExp(`^\\s*[0-9]{1,${18 - decimals}}(\\.[0-9]{1,${decimals}})?\\s*$`);
  const wrong = t(required ? "decimal.positive" : "decimal.wrong", { decimals });
  return (
    <Form.Item
      name={name}
      label={hideLabel ? undefined : label}
      extra={extra}
      validateTrigger="onSubmit"
      validateFirst
      rules={[
        ...(required ? [{ required, whitespace: true, message: t("required") }] : []),
        { pattern: number, message: wrong },
        ...(required ? [{ pattern: /[1-9]/, message: wrong }] : []),
      ]}
    >
      <Input
        aria-label={hideLabel ? label : undefined}
        autoComplete="off"
        inputMode="decimal"
        suffix={unit}
        // left out, not false: the form decides then
        {...(props.disabled && { disabled: true })}
      />
    </Form.Item>
  );
}
