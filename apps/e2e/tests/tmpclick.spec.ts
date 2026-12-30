import { expect } from "@playwright/test";
import { newPage, operator, test } from "./system";

for (const reducedMotion of ["no-preference", "reduce"] as const)
  for (const part of [1, 2, 3, 4])
    test(`tmp ${reducedMotion} ${part}`, async ({ browser }) => {
      test.setTimeout(400_000);
      const ops = await operator(browser);
      const state = await ops.context().storageState();
      const page = await newPage(browser, { storageState: state, reducedMotion });
      await page.addInitScript(() => {
        const log: string[] = ((window as unknown as { log: string[] }).log = []);
        const name = (target: EventTarget | null) => {
          const one = target as HTMLElement | null;
          const button = one?.closest?.("button");
          return button ? `button:${button.textContent}` : `${one?.tagName}.${String(one?.className).slice(0, 60)}`;
        };
        for (const kind of ["mousedown", "mouseup", "click", "submit"])
          window.addEventListener(
            kind,
            (event) => {
              const modal = document.querySelector(".ant-modal");
              const box = modal?.getBoundingClientRect();
              log.push(
                `${kind} ${Math.round(performance.now())} ${name(event.target)} modal=${modal?.className.replace(/css-\S+/g, "")} w=${Math.round(box?.width ?? 0)}`,
              );
            },
            true,
          );
      });
      await page.goto(process.env.E2E_ADMIN_URL!);
      let lost = 0;
      for (let n = 0; n < 120; n++) {
        await page.getByRole("button", { name: "Open company" }).click();
        await page.evaluate(() => ((window as unknown as { log: string[] }).log.length = 0));
        await page.getByRole("dialog").getByRole("button", { name: "Open company" }).click();
        const arrived = await page
          .locator(".ant-form-item-explain-error")
          .first()
          .waitFor({ timeout: 700 })
          .then(() => true, () => false);
        if (!arrived) {
          lost++;
          const log = await page.evaluate(() => (window as unknown as { log: string[] }).log.join("\n    "));
          console.log(`LOSTONE ${reducedMotion} ${n}\n    ${log}`);
        }
        await page.getByRole("dialog").getByRole("button", { name: "Cancel" }).click();
        await expect(page.getByRole("dialog")).toHaveCount(0);
      }
      console.log("LOST", reducedMotion, lost, "of 120");
    });
