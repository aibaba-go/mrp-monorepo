import { call } from "@mrp/api-client";
import { EntryPage, SignInForm, useSignedIn } from "@mrp/ui";

import { useT } from "../../i18n";
import { api } from "../../services";

export function UserSignInForm({ done }: { done: () => void | Promise<void> }) {
  const t = useT();
  return (
    <SignInForm
      email
      nameLabel={t("email")}
      submit={(email, password) =>
        call(api.POST("/api/v1/auth/sign-in", { body: { email, password } }))
      }
      done={done}
    />
  );
}

/** PG-IAM-01 */
export function SignInPage() {
  const t = useT();
  return (
    <EntryPage title={t("signIn.title")}>
      <UserSignInForm done={useSignedIn()} />
    </EntryPage>
  );
}
