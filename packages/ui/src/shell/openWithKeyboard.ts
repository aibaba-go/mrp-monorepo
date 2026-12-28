import type { MenuProps } from "antd";
import type { NavigateFunction } from "react-router";

/** For a menu whose labels are links and whose keys are their paths. The focus can be
 * on the entry instead of the link inside; Enter would then do nothing (FR-COM-22). */
export function openWithKeyboard(
  navigate: NavigateFunction,
  stateOf: (path: string) => unknown = () => undefined,
): MenuProps["onClick"] {
  return ({ key, domEvent }) => {
    if (domEvent.type === "keydown" && !(domEvent.target as Element).closest("a"))
      void navigate(key, { state: stateOf(key) });
  };
}
