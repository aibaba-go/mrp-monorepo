import { call } from "@mrp/api-client";
import { EntryPage, SignInForm, useSignedIn } from "@mrp/ui";
import { Alert, Typography } from "antd";
import { Link, useLocation } from "react-router";

import { useT } from "../../i18n";
import { api } from "../../services";
import { PASSWORD_CHANGED } from "./passwordChanged";

export function UserSignInForm(props: { email?: string; done: () => void | Promise<void> }) {
  const t = useT();
  return (
    <SignInForm
      email
      initialName={props.email}
      nameLabel={t("email")}
      submit={(email, password) =>
        call(api.POST("/api/v1/auth/sign-in", { body: { email, password } }))
      }
      done={props.done}
    />
  );
}

export function ForgotPasswordLink() {
  const t = useT();
  return (
    <Typography.Paragraph style={{ margin: "16px 0 0" }}>
      <Link to="/forgot-password">{t("forgot.link")}</Link>
    </Typography.Paragraph>
  );
}

/** PG-IAM-01 */
export function SignInPage() {
  const t = useT();
  const { state } = useLocation();
  return (
    <EntryPage title={t("signIn.title")}>
      {state === PASSWORD_CHANGED && (
        <Alert
          role="status"
          type="success"
          showIcon
          message={t("newPassword.done")}
          style={{ marginBottom: 16 }}
        />
      )}
      <UserSignInForm done={useSignedIn()} />
      <ForgotPasswordLink />
    </EntryPage>
  );
}
