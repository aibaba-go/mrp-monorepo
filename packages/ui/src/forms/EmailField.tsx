import { Form, Input } from "antd";

import { useUiT } from "../i18n/messages";

/** Only an obvious mistake is caught here; the backend decides. */
export const looksLikeEmail = /^\s*[^@\s]+@[^@\s]+\.[^@\s]+\s*$/;

export function EmailField(props: {
  name: string;
  label: string;
  autoFocus?: boolean;
  /** "username" where it is the person's own. */
  autoComplete?: string;
}) {
  const t = useUiT();
  return (
    <Form.Item
      name={props.name}
      label={props.label}
      validateTrigger="onSubmit"
      validateFirst
      rules={[
        { required: true, whitespace: true, message: t("required") },
        { pattern: looksLikeEmail, message: t("emailWrong") },
      ]}
    >
      <Input
        autoFocus={props.autoFocus}
        autoComplete={props.autoComplete ?? "off"}
        inputMode="email"
      />
    </Form.Item>
  );
}
