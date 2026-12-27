import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import { COLORS, contrast, type ColorToken } from "./tokens";

const css = readFileSync(new URL("./styles/tokens.css", import.meta.url), "utf8");

describe("design tokens (STD-008)", () => {
  it("tokens.css has exactly the colours of tokens.ts", () => {
    const inCss = Object.fromEntries(
      [...css.matchAll(/--([\w-]+):\s*(#\w{6});/g)].map((m) => [m[1], m[2]]),
    );
    expect(inCss).toEqual(COLORS);
  });

  it.each<[ColorToken, ColorToken]>([
    ["text", "surface"],
    ["text-secondary", "surface"],
    ["text-secondary", "bg"],
    ["on-primary", "primary"],
    ["on-primary", "primary-hover"],
    ["on-primary", "danger"],
    ["primary", "surface"],
    ["primary-pressed", "primary-soft"],
    ["success-text", "success-bg"],
    ["warning-text", "warning-bg"],
    ["danger-text", "danger-bg"],
    ["info-text", "info-bg"],
  ])("%s on %s can be read (4.5:1)", (foreground, background) => {
    expect(contrast(COLORS[foreground], COLORS[background])).toBeGreaterThanOrEqual(4.5);
  });

  it("contrast is WCAG", () => {
    expect(contrast("#FFFFFF", "#000000")).toBe(21);
    expect(contrast("#99A1B0", "#FFFFFF")).toBe(2.6);
  });
});
