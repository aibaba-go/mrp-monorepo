import { ApiError, call } from "@mrp/api-client";
import { announceSessionChange, EntryPage, ErrorAlert, useErrorText, useFormSubmit } from "@mrp/ui";
import { Alert, Button, Form, Input, Typography } from "antd";
import { useState } from "react";
import { Link, useNavigate } from "react-router";

import { useT } from "../../i18n";
import { api } from "../../services";
import { useLinkSecret } from "./linkSecret";
import { NewPasswordFields } from "./NewPasswordFields";
import { PASSWORD_CHANGED } from "./passwordChanged";

const failedWith = (error: unknown, code: string) =>
  error instanceof ApiError && error.code === code;

/** PG-IAM-02: asks for a link by mail. */
export function ForgotPasswordPage() {
  const t = useT();
  const [form] = Form.useForm<{ email: string }>();
  const [sentTo, setSentTo] = useState<string>();
  const { run, pending, error } = useFormSubmit(form, async ({ email }) => {
    await call(api.POST("/api/v1/auth/password-reset/request", { body: { email } }));
    setSentTo(email.trim());
  });
  return (
    <EntryPage title={t("forgot.title")}>
      {failedWith(error, "email_unavailable") ? (
        <Alert
          role="alert"
          type="info"
          showIcon
          message={t("forgot.noMail")}
          description={t("forgot.noMailHint")}
        />
      ) : sentTo ? (
        <Alert
          role="status"
          type="success"
          showIcon
          message={t("forgot.sent", { email: sentTo })}
          description={t("forgot.sentHint")}
        />
      ) : (
        <Form form={form} layout="vertical" requiredMark={false} onFinish={(v) => void run(v)}>
          <Typography.Paragraph type="secondary">{t("forgot.hint")}</Typography.Paragraph>
          <ErrorAlert error={error} />
          <Form.Item
            name="email"
            label={t("email")}
            validateTrigger="onSubmit"
            rules={[{ required: true, whitespace: true, message: t("required") }]}
          >
            <Input autoFocus autoComplete="username" inputMode="email" />
          </Form.Item>
          <Button type="primary" htmlType="submit" block loading={pending}>
            {t("forgot.send")}
          </Button>
        </Form>
      )}
      <Typography.Paragraph style={{ margin: "16px 0 0" }}>
        <Link to="/sign-in">{t("toSignIn")}</Link>
      </Typography.Paragraph>
    </EntryPage>
  );
}

/** PG-IAM-02: the page that a reset link opens. */
export function NewPasswordPage() {
  const t = useT();
  const secret = useLinkSecret();
  return (
    <EntryPage title={t("newPassword.title")}>
      {secret ? (
        <NewPasswordForm key={secret} secret={secret} />
      ) : (
        <AskAgain message={t("link.missing")} />
      )}
    </EntryPage>
  );
}

function AskAgain({ message }: { message: string }) {
  const t = useT();
  return (
    <Alert
      role="alert"
      type="warning"
      showIcon
      message={message}
      description={<Link to="/forgot-password">{t("newPassword.askAgain")}</Link>}
    />
  );
}

function NewPasswordForm({ secret }: { secret: string }) {
  const t = useT();
  const errorText = useErrorText();
  const navigate = useNavigate();
  const [form] = Form.useForm<{ password: string; repeated: string }>();
  const { run, pending, error } = useFormSubmit(form, async ({ password }) => {
    await call(
      api.POST("/api/v1/auth/password-reset/confirm", { body: { token: secret, password } }),
    );
    announceSessionChange(); // every session of this account has ended
    void navigate("/sign-in", { replace: true, state: PASSWORD_CHANGED });
  });
  if (failedWith(error, "link_invalid")) return <AskAgain message={errorText(error)} />;
  return (
    <Form form={form} layout="vertical" requiredMark={false} onFinish={(v) => void run(v)}>
      <ErrorAlert error={error} />
      <NewPasswordFields name="password" label={t("password.new")} />
      <Button type="primary" htmlType="submit" block loading={pending}>
        {t("newPassword.save")}
      </Button>
    </Form>
  );
}
