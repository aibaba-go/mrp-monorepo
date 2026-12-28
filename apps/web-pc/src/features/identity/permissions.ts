import { RESOURCES } from "@mrp/api-client";

import type { TextKey, useT } from "../../i18n";

export type Resource = keyof typeof RESOURCES;
export const ACTIONS = ["read", "create", "update", "delete"] as const;
export type Action = (typeof ACTIONS)[number];

export const resources = Object.keys(RESOURCES) as Resource[];
export const hasAction = (resource: Resource, action: Action) =>
  (RESOURCES[resource] as readonly string[]).includes(action);

/** Doing anything includes seeing it: a ticked action ticks "read", and without "read" nothing
 * of the resource is left (AC-IAM-53). */
export function toggled(given: string[], resource: Resource, action: Action): string[] {
  const permission = `${resource}:${action}`;
  if (!given.includes(permission)) return [...new Set([...given, `${resource}:read`, permission])];
  return given.filter((other) =>
    action === "read" ? !other.startsWith(`${resource}:`) : other !== permission,
  );
}

export const samePermissions = (a: string[], b: string[]) =>
  [...a].sort().join() === [...b].sort().join();

/** "Roles: View" for "roles:read". */
export function permissionName(t: ReturnType<typeof useT>, permission: string): string {
  const [resource, action] = permission.split(":");
  return `${t(`resource.${resource}` as TextKey)}: ${t(`action.${action}` as TextKey)}`;
}
