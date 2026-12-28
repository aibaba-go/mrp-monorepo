import { Typography } from "antd";

import { useT } from "../../i18n";

/** In the dialog after a visit has ended. It closes by itself as soon as the operator has entered
 * the same company again in another tab, because all tabs share the session (AC-ADM-25). */
export function VisitEnded() {
  const t = useT();
  return (
    <>
      <Typography.Paragraph>{t("visit.ended")}</Typography.Paragraph>
      <a href="/sign-in">{t("toSignIn")}</a>
    </>
  );
}
