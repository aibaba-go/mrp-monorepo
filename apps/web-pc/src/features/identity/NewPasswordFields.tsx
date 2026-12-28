import { Form, Input } from "antd";

import { useT } from "../../i18n";

/** A new password, typed twice. Whether it is good enough is for the backend to say. */
export function NewPasswordFields({ name, label }: { name: string; label: string }) {
  const t = useT();
  return (
    <>
      <Form.Item
        name={name}
        label={label}
        extra={t("password.rule")}
        validateTrigger="onSubmit"
        rules={[{ required: true, message: t("required") }]}
      >
        <Input.Password autoComplete="new-password" />
      </Form.Item>
      <Form.Item
        name="repeated"
        label={t("password.repeat")}
        validateTrigger="onSubmit"
        rules={[
          { required: true, message: t("required") },
          ({ getFieldValue }) => ({
            validator: (_, value) =>
              !value || value === getFieldValue(name)
                ? Promise.resolve()
                : Promise.reject(new Error(t("password.different"))),
          }),
        ]}
      >
        <Input.Password autoComplete="new-password" />
      </Form.Item>
    </>
  );
}
