import { ApiError, MESSAGE_KEYS } from "@mrp/api-client";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Button, Form, Input } from "antd";
import { createMemoryRouter, Link, RouterProvider } from "react-router";
import { beforeEach, expect, it, vi } from "vitest";

import { errorCatalog } from "../errors/messages";
import { useLanguage } from "../i18n/language";
import { page, safePath } from "../session/page";
import { ConfirmDialog, LinkDialog, useUnsaved } from "./dialogs";
import { useFormSubmit } from "./useSubmit";

beforeEach(() => {
  page.leaving = false;
  act(() => useLanguage.getState().setLang("en"));
});

it("AC-COM-29 every reason of the backend has a text", () => {
  const without = MESSAGE_KEYS.filter((key) => !errorCatalog.en[key]?.trim());
  expect(without).toEqual([]);
});

function RoleForm({ save }: { save: (name: string) => Promise<unknown> }) {
  const [form] = Form.useForm<{ name: string }>();
  const { run, pending, error } = useFormSubmit(form, ({ name }) => save(name), {
    "error.name_taken": "name",
  });
  return (
    <Form form={form} onFinish={(values) => void run(values)}>
      {error ? <p>general error</p> : null}
      <Form.Item name="name" label="Name">
        <Input />
      </Form.Item>
      <Button htmlType="submit" loading={pending}>
        Save
      </Button>
    </Form>
  );
}

it("AC-COM-27 a refusal stands at its field and the input stays", async () => {
  const save = () => Promise.reject(new ApiError(409, "name_taken", "error.name_taken"));
  render(<RoleForm save={save} />);
  await userEvent.type(screen.getByLabelText("Name"), "Night shift");
  await userEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(await screen.findByText("This name is already in use.")).toBeInTheDocument();
  expect(screen.getByLabelText("Name")).toHaveValue("Night shift");
  expect(screen.queryByText("general error")).toBeNull();
});

it("AC-COM-28 a second click sends nothing", async () => {
  let finish = () => {};
  const save = vi.fn(() => new Promise<void>((done) => (finish = done)));
  render(<RoleForm save={save} />);
  const button = screen.getByRole("button", { name: "Save" });
  await userEvent.dblClick(button);
  await userEvent.click(button);
  expect(save).toHaveBeenCalledTimes(1);
  await act(async () => finish());
  await userEvent.click(button);
  await waitFor(() => expect(save).toHaveBeenCalledTimes(2));
});

it("a refused confirmation says why and stays open", async () => {
  const close = vi.fn();
  const refuse = () => Promise.reject(new ApiError(409, "role_in_use", "error.role_in_use"));
  render(
    <ConfirmDialog title="Delete Sales?" action="Delete role" onConfirm={refuse} onClose={close}>
      It cannot be restored.
    </ConfirmDialog>,
  );
  await userEvent.click(screen.getByRole("button", { name: "Delete role" }));
  expect(await screen.findByText(/still use this role/)).toBeInTheDocument();
  expect(close).not.toHaveBeenCalled();
});

it("a link is copied, or selected where the browser does not allow that", async () => {
  const user = userEvent.setup(); // brings a clipboard
  render(
    <LinkDialog title="Invitation" link="http://x/#token=1" onClose={() => {}}>
      For Bob
    </LinkDialog>,
  );
  await user.click(screen.getByRole("button", { name: "Copy" }));
  expect(await screen.findByText("Copied")).toBeInTheDocument();
  expect(await navigator.clipboard.readText()).toBe("http://x/#token=1");
  vi.spyOn(navigator.clipboard, "writeText").mockRejectedValue(new Error("denied"));
  await user.click(screen.getByRole("button", { name: "Copy" }));
  expect(await screen.findByText(/Ctrl\+C/)).toBeInTheDocument();
});

function openEditor(changed: boolean) {
  function Editor() {
    const { dialog, saved } = useUnsaved(changed);
    return (
      <>
        {dialog}
        <Link to="/members">Members</Link>
        <Link to="/members" onClick={saved}>
          Save and close
        </Link>
      </>
    );
  }
  const router = createMemoryRouter([
    { path: "/", element: <Editor /> },
    { path: "/members", element: <p>members page</p> },
  ]);
  render(<RouterProvider router={router} />);
}

it("AC-COM-30 asks before changes are lost", async () => {
  openEditor(true);
  await userEvent.click(screen.getByRole("link", { name: "Members" }));
  await userEvent.click(await screen.findByRole("button", { name: "Keep editing" }));
  expect(screen.getByRole("link", { name: "Members" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("link", { name: "Members" }));
  await userEvent.click(await screen.findByRole("button", { name: "Discard changes" }));
  expect(await screen.findByText("members page")).toBeInTheDocument();
});

it.each([
  ["nothing was changed", false, "Members"],
  ["the changes were saved", true, "Save and close"],
])("does not ask when %s", async (_, changed, link) => {
  openEditor(changed);
  await userEvent.click(screen.getByRole("link", { name: link }));
  expect(await screen.findByText("members page")).toBeInTheDocument();
});

it("the browser asks when the tab is closed, but not when we leave on purpose", () => {
  const closing = () => {
    const event = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(event);
    return event.defaultPrevented;
  };
  openEditor(true);
  expect(closing()).toBe(true);
  page.leaving = true;
  expect(closing()).toBe(false);
});

it.each([
  ["/c/a/settings?x=1#y", "/c/a/settings?x=1#y"],
  [null, "/"],
  ["", "/"],
  ["https://example.com", "/"],
  ["//example.com/a", "/"],
  ["/\\example.com", "/"],
  ["/\t/example.com", "/"],
  ["javascript:alert(1)", "/"],
])("AC-COM-15 after signing in, %j leads to %s", (next, path) => {
  expect(safePath(next)).toBe(path);
});
