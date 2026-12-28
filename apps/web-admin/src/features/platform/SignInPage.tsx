import { call } from "@mrp/api-client";
import { EntryPage, SignInForm, useSignedIn } from "@mrp/ui";

import { useT } from "../../i18n";
import { api } from "../../services";

export function OperatorSignInForm({ done }: { done: () => void | Promise<void> }) {
  const t = useT();
  return (
    <SignInForm
      nameLabel={t("username")}
      submit={(username, password) =>
        call(api.POST("/api/v1/admin/auth/sign-in", { body: { username, password } }))
      }
      done={done}
    />
  );
}

/** PG-ADM-01 */
export function SignInPage() {
  const t = useT();
  return (
    <EntryPage title={t("title")}>
      <OperatorSignInForm done={useSignedIn()} />
    </EntryPage>
  );
}
