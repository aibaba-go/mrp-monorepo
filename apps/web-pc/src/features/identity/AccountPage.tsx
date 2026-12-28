import { call } from "@mrp/api-client";
import {
  ErrorAlert,
  LanguageSwitch,
  PageHeader,
  useFormSubmit,
  useMe,
  useRefreshMe,
  useUnsaved,
} from "@mrp/ui";
import { Alert, Button, Card, Form, Input } from "antd";
import { useState } from "react";

import { useT } from "../../i18n";
import type { Me } from "../../layout/company";
import { api } from "../../services";
import "./AccountPage.css";
import { NewPasswordFields } from "./NewPasswordFields";
import { useSaveLanguage } from "./saveLanguage";

/** PG-IAM-04: my own name, language and password (FR-IAM-21). */
export function AccountPage() {
  const t = useT();
  const [nameChanged, setNameChanged] = useState(false);
  const [passwordTyped, setPasswordTyped] = useState(false);
  const { dialog } = useUnsaved(nameChanged || passwordTyped);
  return (
    <>
      {dialog}
      <PageHeader title={t("account")} />
      <div className="account">
        <Profile onChanged={setNameChanged} />
        <Password onChanged={setPasswordTyped} />
      </div>
    </>
  );
}

function Profile({ onChanged }: { onChanged: (changed: boolean) => void }) {
  const t = useT();
  const me = useMe<Me>();
  const refreshMe = useRefreshMe();
  const saveLanguage = useSaveLanguage();
  const [saved, setSaved] = useState(false);
  const [form] = Form.useForm<{ name: string }>();
  const { run, pending, error } = useFormSubmit(form, async ({ name }) => {
    await call(api.PATCH("/api/v1/me", { body: { name } }));
    form.setFieldValue("name", name.trim());
    onChanged(false);
    setSaved(true);
    await refreshMe();
  });
  return (
    <Card title={t("account.profile")}>
      <Form
        form={form}
        layout="vertical"
        requiredMark={false}
        initialValues={{ name: me.name }}
        onValuesChange={(_, { name }) => {
          setSaved(false);
          onChanged(name !== me.name);
        }}
        onFinish={(values) => void run(values)}
      >
        <ErrorAlert error={error} />
        <Form.Item label={t("email")}>{me.email}</Form.Item>
        <Form.Item label={t("language")} extra={t("account.languageHint")}>
          <LanguageSwitch onChosen={saveLanguage} />
        </Form.Item>
        <Form.Item
          name="name"
          label={t("name")}
          validateTrigger="onSubmit"
          rules={[{ required: true, whitespace: true, message: t("required") }]}
        >
          <Input autoComplete="name" maxLength={100} />
        </Form.Item>
        {saved && <Done message={t("account.nameSaved")} />}
        <Button type="primary" htmlType="submit" loading={pending}>
          {t("account.saveName")}
        </Button>
      </Form>
    </Card>
  );
}

function Password({ onChanged }: { onChanged: (changed: boolean) => void }) {
  const t = useT();
  const [saved, setSaved] = useState(false);
  const [form] = Form.useForm<{
    current_password: string;
    new_password: string;
    repeated: string;
  }>();
  const { run, pending, error } = useFormSubmit(
    form,
    async ({ current_password, new_password }) => {
      await call(api.PUT("/api/v1/me/password", { body: { current_password, new_password } }));
      form.resetFields();
      onChanged(false);
      setSaved(true);
    },
  );
  return (
    <Card title={t("account.password")}>
      <Form
        form={form}
        layout="vertical"
        requiredMark={false}
        onValuesChange={(_, values) => {
          setSaved(false);
          onChanged(Object.values(values).some(Boolean));
        }}
        onFinish={(values) => void run(values)}
      >
        <ErrorAlert error={error} />
        <Form.Item
          name="current_password"
          label={t("password.current")}
          validateTrigger="onSubmit"
          rules={[{ required: true, message: t("required") }]}
        >
          <Input.Password autoComplete="current-password" />
        </Form.Item>
        <NewPasswordFields name="new_password" label={t("password.new")} />
        {saved && <Done message={t("account.passwordSaved")} />}
        <Button type="primary" htmlType="submit" loading={pending}>
          {t("account.savePassword")}
        </Button>
      </Form>
    </Card>
  );
}

function Done({ message }: { message: string }) {
  return (
    <Alert role="status" type="success" showIcon message={message} style={{ marginBottom: 16 }} />
  );
}
