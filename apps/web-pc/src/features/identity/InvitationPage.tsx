import { ApiError, call, type components } from "@mrp/api-client";
import {
  announceSessionChange,
  EntryPage,
  ErrorAlert,
  ErrorPanel,
  Loading,
  useErrorText,
  useFormSubmit,
  useLanguage,
  useSubmit,
} from "@mrp/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, Form, Input, Space, Typography } from "antd";
import { Link, useNavigate } from "react-router";

import { useT } from "../../i18n";
import { api } from "../../services";
import { useLinkSecret } from "./linkSecret";
import { NewPasswordFields } from "./NewPasswordFields";
import { ForgotPasswordLink, UserSignInForm } from "./SignInPage";

/** Who is signed in in this browser, or null. */
async function whoIsHere(): Promise<components["schemas"]["Me"] | null> {
  try {
    return await call(api.GET("/api/v1/me"));
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return null;
    throw error;
  }
}

/** PG-IAM-03: the page that an invitation link opens. */
export function InvitationPage() {
  const t = useT();
  const secret = useLinkSecret();
  return (
    <EntryPage title={t("invitation.title")}>
      {secret ? (
        <OpenInvitation key={secret} secret={secret} />
      ) : (
        <NotValid message={t("link.missing")} />
      )}
    </EntryPage>
  );
}

function NotValid({ message }: { message: string }) {
  const t = useT();
  return (
    <>
      <Alert
        role="alert"
        type="warning"
        showIcon
        message={message}
        description={t("invitation.askAgain")}
      />
      <Typography.Paragraph style={{ margin: "16px 0 0" }}>
        <Link to="/">{t("toStart")}</Link>
      </Typography.Paragraph>
    </>
  );
}

function OpenInvitation({ secret }: { secret: string }) {
  const t = useT();
  const errorText = useErrorText();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const { data, error, refetch, isFetching } = useQuery({
    queryKey: ["invitation", secret],
    queryFn: async () => {
      const [invitation, me] = await Promise.all([
        call(api.POST("/api/v1/auth/invitation/open", { body: { token: secret } })),
        whoIsHere(),
      ]);
      return { invitation, me };
    },
  });

  const join = async (account?: { name: string; password: string }) => {
    try {
      const { company_id } = await call(
        api.POST("/api/v1/auth/invitation/accept", { body: { token: secret, ...account } }),
      );
      if (account) {
        // The new account speaks the language of this page (AC-COM-32). The person has joined
        // already: a failure here must not look like a failed invitation.
        const { lang } = useLanguage.getState();
        await call(api.PATCH("/api/v1/me", { body: { locale: lang } })).catch(() => {});
      }
      queryClient.clear();
      announceSessionChange();
      void navigate(`/c/${company_id}`, { replace: true });
    } catch (thrown) {
      // used, withdrawn, or somebody else signed in meanwhile: show how things are now
      if (thrown instanceof ApiError && [401, 403, 409, 410].includes(thrown.status))
        await refetch();
      throw thrown;
    }
  };

  if (error instanceof ApiError && error.code === "link_invalid")
    return <NotValid message={errorText(error)} />;
  if (error) return <ErrorPanel error={error} retry={() => void refetch()} busy={isFetching} />;
  if (!data) return <Loading />;

  const { invitation, me } = data;
  const sessionChanged = async () => {
    announceSessionChange();
    await refetch();
  };
  return (
    <>
      <Typography.Paragraph>
        {t("invitation.to", { company: invitation.company_name })}
        <br />
        <Typography.Text type="secondary">
          {t("invitation.for", { email: invitation.email })}
        </Typography.Text>
      </Typography.Paragraph>
      {me && me.email !== invitation.email ? (
        <OtherAccount email={invitation.email} current={me.email || me.name} done={sessionChanged} />
      ) : me ? (
        <Join join={() => join()} />
      ) : invitation.has_account ? (
        <>
          <Typography.Paragraph type="secondary">{t("invitation.signIn")}</Typography.Paragraph>
          <UserSignInForm email={invitation.email} done={sessionChanged} />
          <ForgotPasswordLink />
        </>
      ) : (
        <NewAccount email={invitation.email} join={join} />
      )}
    </>
  );
}

function OtherAccount(props: { email: string; current: string; done: () => Promise<void> }) {
  const t = useT();
  const { run, pending, error } = useSubmit(async () => {
    await call(api.POST("/api/v1/auth/sign-out"));
    await props.done();
  });
  return (
    <Space direction="vertical" size={16} style={{ width: "100%" }}>
      <ErrorAlert error={error} />
      <Alert
        role="alert"
        type="warning"
        showIcon
        message={t("invitation.other", { email: props.email, current: props.current })}
      />
      <Button type="primary" block loading={pending} onClick={() => void run()}>
        {t("invitation.signOut")}
      </Button>
      <Link to="/">{t("toStart")}</Link>
    </Space>
  );
}

function Join({ join }: { join: () => Promise<void> }) {
  const t = useT();
  const { run, pending, error } = useSubmit(join);
  return (
    <>
      <ErrorAlert error={error} />
      <Button type="primary" block autoFocus loading={pending} onClick={() => void run()}>
        {t("invitation.join")}
      </Button>
    </>
  );
}

function NewAccount(props: {
  email: string;
  join: (account: { name: string; password: string }) => Promise<void>;
}) {
  const t = useT();
  const [form] = Form.useForm<{ name: string; password: string; repeated: string }>();
  const { run, pending, error } = useFormSubmit(form, ({ name, password }) =>
    props.join({ name, password }),
  );
  return (
    <Form form={form} layout="vertical" requiredMark={false} onFinish={(v) => void run(v)}>
      <ErrorAlert error={error} />
      {/* so that password managers store the password under this email */}
      <input type="hidden" autoComplete="username" value={props.email} readOnly />
      <Form.Item
        name="name"
        label={t("yourName")}
        validateTrigger="onSubmit"
        rules={[{ required: true, whitespace: true, message: t("required") }]}
      >
        <Input autoFocus autoComplete="name" maxLength={100} />
      </Form.Item>
      <NewPasswordFields name="password" label={t("password.new")} />
      <Button type="primary" htmlType="submit" block loading={pending}>
        {t("invitation.create")}
      </Button>
    </Form>
  );
}
