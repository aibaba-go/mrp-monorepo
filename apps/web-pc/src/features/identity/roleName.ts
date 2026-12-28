import type { components } from "@mrp/api-client";

import type { TextKey, useT } from "../../i18n";

type Role = Pick<components["schemas"]["RoleSummary"], "name" | "preset">;

/** Preset roles have a name in every language until the company renames them (FR-IAM-19). */
export function roleName(t: ReturnType<typeof useT>, role: Role): string {
  return role.name ?? t(`role.${role.preset}` as TextKey);
}
