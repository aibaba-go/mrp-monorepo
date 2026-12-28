import { ApiError, call } from "@mrp/api-client";
import { EmailField, ErrorAlert, LinkDialog, PageHeader, useDialog, useFormSubmit } from "@mrp/ui";
import { Alert, Button, Form, Typography } from "antd";

import { useT } from "../../i18n";
import { api } from "../../services";

/** PG-ADM-03: a link for somebody who cannot sign in (FR-ADM-07). */
export function PasswordResetPage() {
  const t = useT();
  const [form] = Form.useForm<{ email: string }>();
  const { dialog, open, close } = useDialog<{ email: string; link: string }>();
  const { run, pending, error } = useFormSubmit(form, async ({ email }) => {
    try {
      const { link } = await call(api.POST("/api/v1/admin/password-reset", { body: { email } }));
      open({ email: email.trim(), link });
      form.resetFields();
    } catch (thrown) {
      if (!(thrown instanceof ApiError && thrown.code === "not_found")) throw thrown;
      form.setFields([{ name: "email", errors: [t("reset.nobody")] }]);
    }
  });
  return (
    <>
      <PageHeader title={t("reset")} />
      <Form
        form={form}
        layout="vertical"
        requiredMark={false}
        onFinish={(values) => void run(values)}
        style={{ maxWidth: 560 }}
      >
        <Alert
          type="warning"
          showIcon
          message={t("reset.check")}
          description={t("reset.checkHint")}
          style={{ marginBottom: 24 }}
        />
        <ErrorAlert error={error} />
        <EmailField name="email" label={t("reset.email")} />
        <Button type="primary" htmlType="submit" loading={pending}>
          {t("reset.create")}
        </Button>
      </Form>
      {dialog && (
        <LinkDialog title={t("reset.link")} link={dialog.link} onClose={close}>
          <Typography.Text>{t("reset.give", { email: dialog.email })}</Typography.Text>
        </LinkDialog>
      )}
    </>
  );
}
