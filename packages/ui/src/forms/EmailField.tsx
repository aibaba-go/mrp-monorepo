import { Form, Input } from "antd";

import { useUiT } from "../i18n/messages";

/** Only an obvious mistake is caught here; the backend decides. */
export const looksLikeEmail = /^\s*[^@\s]+@[^@\s]+\.[^@\s]+\s*$/;

export function EmailField(props: {
  name: string | (string | number)[];
  /** Read out only, where the place of the field says what it is. */
  hideLabel?: boolean;
  label: string;
  autoFocus?: boolean;
  optional?: boolean;
  placeholder?: string;
  /** "username" where it is the person's own. */
  autoComplete?: string;
}) {
  const t = useUiT();
  return (
    <Form.Item
      name={props.name}
      label={props.hideLabel ? undefined : props.label}
      validateTrigger="onSubmit"
      validateFirst
      rules={[
        ...(props.optional ? [] : [{ required: true, whitespace: true, message: t("required") }]),
        { pattern: looksLikeEmail, message: t("emailWrong") },
      ]}
    >
      <Input
        placeholder={props.placeholder}
        aria-label={props.hideLabel ? props.label : undefined}
        autoFocus={props.autoFocus}
        autoComplete={props.autoComplete ?? "off"}
        inputMode="email"
      />
    </Form.Item>
  );
}
