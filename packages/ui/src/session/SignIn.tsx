import { useQueryClient } from "@tanstack/react-query";
import { Button, Card, Form, Input, Typography } from "antd";
import type { ReactNode } from "react";
import { useNavigate, useSearchParams } from "react-router";

import { LanguageSwitch } from "../components/LanguageSwitch";
import { ErrorAlert } from "../errors/ErrorPanel";
import { looksLikeEmail } from "../forms/EmailField";
import { useFormSubmit } from "../forms/useSubmit";
import { useUiT } from "../i18n/messages";
import { announceSessionChange, safePath } from "./page";
import "./SignIn.css";

/** A page outside the frame: the card in the middle, and the language. */
export function EntryPage({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="entry-page">
      <header className="entry-page__header">
        <span className="entry-page__brand">MRP</span>
        <LanguageSwitch />
      </header>
      <main className="entry-page__main">
        <Card className="entry-page__card">
          <Typography.Title level={1} className="entry-page__title">
            {title}
          </Typography.Title>
          {children}
        </Card>
      </main>
    </div>
  );
}

export interface SignInFormProps {
  nameLabel: string;
  /** Emails get the matching keyboard on phones. */
  email?: boolean;
  initialName?: string;
  submit: (name: string, password: string) => Promise<unknown>;
  done: () => void | Promise<void>;
}

export function SignInForm({ nameLabel, email, initialName, submit, done }: SignInFormProps) {
  const t = useUiT();
  const [form] = Form.useForm<{ name: string; password: string }>();
  const { run, pending, error } = useFormSubmit(form, async ({ name, password }) => {
    try {
      await submit(name.trim(), password);
    } catch (thrown) {
      form.setFieldValue("password", ""); // resetFields would drop the focus
      form.getFieldInstance("password")?.focus();
      throw thrown;
    }
    await done();
  });
  return (
    <Form
      form={form}
      name="sign-in" // its fields must not share an id with those of the page below the dialog
      layout="vertical"
      requiredMark={false}
      onFinish={(values) => void run(values)}
    >
      <ErrorAlert error={error} />
      <Form.Item
        name="name"
        label={nameLabel}
        initialValue={initialName}
        validateTrigger="onSubmit"
        rules={[
          { required: true, whitespace: true, message: t("required") },
          ...(email ? [{ pattern: looksLikeEmail, message: t("emailWrong") }] : []),
        ]}
      >
        <Input autoFocus={!initialName} autoComplete="username" inputMode={email ? "email" : undefined} />
      </Form.Item>
      <Form.Item
        name="password"
        label={t("password")}
        rules={[{ required: true, message: t("required") }]}
        validateTrigger="onSubmit"
      >
        <Input.Password autoFocus={!!initialName} autoComplete="current-password" />
      </Form.Item>
      <Button type="primary" htmlType="submit" block loading={pending}>
        {t("signIn")}
      </Button>
    </Form>
  );
}

/** After signing in on a page of its own: forget the person before, then open the wanted page. */
export function useSignedIn() {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [search] = useSearchParams();
  return () => {
    queryClient.clear();
    announceSessionChange();
    void navigate(safePath(search.get("next")), { replace: true });
  };
}
