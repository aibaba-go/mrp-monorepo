import { Button, Form, Input, Modal, Space, Typography, type FormInstance, type InputRef } from "antd";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { useBlocker } from "react-router";

import { ErrorAlert } from "../errors/ErrorPanel";
import { useUiT } from "../i18n/messages";
import { page } from "../session/page";
import { useFormSubmit, useSubmit, type FieldOf } from "./useSubmit";

/** Which dialog of a page is open: one after the other, never two. After the last one the focus
 * goes back to the button that opened the first (AC-COM-34). */
export function useDialog<D>() {
  const [dialog, setDialog] = useState<D>();
  const opener = useRef<Element | null>(null);
  const open = (next: D) => {
    if (dialog === undefined) opener.current = document.activeElement;
    setDialog(next);
  };
  const close = () => setDialog(undefined);
  useEffect(() => {
    if (dialog !== undefined || !opener.current) return;
    const button = opener.current;
    opener.current = null;
    // the button may be gone with its row: then the page itself
    const target = button.isConnected ? button : document.getElementById("page");
    if (target instanceof HTMLElement) target.focus();
  }, [dialog]);
  return { dialog, open, close };
}

/** Says what will happen, then does it. A refusal is shown here and changes nothing.
 * `onConfirm` closes the dialog, or opens the next one. */
export function ConfirmDialog(props: {
  title: string;
  children: ReactNode;
  /** A verb: "Deactivate", never "OK". */
  action: string;
  danger?: boolean;
  onConfirm: () => Promise<unknown>;
  onClose: () => void;
}) {
  const t = useUiT();
  const { run, pending, error } = useSubmit(props.onConfirm);
  return (
    <Modal
      open
      title={props.title}
      okText={props.action}
      okButtonProps={{ danger: props.danger }}
      confirmLoading={pending}
      cancelText={t("cancel")}
      onOk={() => void run()}
      onCancel={props.onClose}
    >
      <ErrorAlert error={error} />
      {props.children}
    </Modal>
  );
}

/** A short form. `submit` closes the dialog, or opens the next one. */
export function FormDialog<V extends object>(props: {
  title: string;
  action: string;
  submit: (values: V) => Promise<unknown>;
  fieldOf?: FieldOf<V>;
  initialValues?: Partial<V>;
  onClose: () => void;
  children: ReactNode;
}) {
  const t = useUiT();
  const id = useId().replaceAll(":", ""); // as in SignInForm: no id twice on a page
  const [form] = Form.useForm() as [FormInstance<V>];
  const [changed, setChanged] = useState(false);
  const unsaved = useUnsaved(changed);
  const { run, pending, error } = useFormSubmit(form, props.submit, props.fieldOf);
  return (
    <Modal
      open
      title={props.title}
      okText={props.action}
      okButtonProps={{ htmlType: "submit", form: id }}
      confirmLoading={pending}
      cancelText={t("cancel")}
      maskClosable={false}
      onCancel={props.onClose}
      // not autoFocus: a dialog that is still appearing cannot take the focus
      afterOpenChange={(open) => {
        const element = document.getElementById(id);
        if (open && !element?.contains(document.activeElement))
          element?.querySelector("input")?.focus();
      }}
    >
      {unsaved.dialog}
      <Form
        name={id}
        form={form}
        layout="vertical"
        requiredMark={false}
        initialValues={props.initialValues}
        onValuesChange={() => setChanged(true)}
        onFinish={(values) => void run(values)}
      >
        <ErrorAlert error={error} />
        {props.children}
      </Form>
    </Modal>
  );
}

/** A link with a secret: it can be read here and never again. */
export function LinkDialog(props: {
  title: string;
  link: string;
  children: ReactNode;
  onClose: () => void;
}) {
  const t = useUiT();
  const input = useRef<InputRef>(null);
  const copyButton = useRef<HTMLButtonElement>(null);
  const [copied, setCopied] = useState<"done" | "by-hand">();
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(props.link);
      setCopied("done");
    } catch {
      // not allowed by the browser: select it, so that the person can copy it
      input.current?.focus({ cursor: "all" });
      setCopied("by-hand");
    }
  };
  return (
    <Modal
      open
      title={props.title}
      closable={false}
      maskClosable={false}
      keyboard={false}
      footer={<Button onClick={props.onClose}>{t("close")}</Button>}
      afterOpenChange={(open) => open && copyButton.current?.focus()}
    >
      <Space direction="vertical" size={12} style={{ width: "100%" }}>
        {props.children}
        <Space.Compact block>
          <Input ref={input} readOnly value={props.link} aria-label={t("link")} />
          <Button ref={copyButton} type="primary" onClick={() => void copy()}>
            {t("copy")}
          </Button>
        </Space.Compact>
        <Typography.Text role="status" type="secondary">
          {copied === "done" ? t("copied") : copied ? t("copyByHand") : t("linkOnce")}
        </Typography.Text>
      </Space>
    </Modal>
  );
}

/** Asks before a form with changes is left (FR-COM-07). Render `dialog`; call `saved()` before
 * leaving the page after a successful save. */
export function useUnsaved(changed: boolean) {
  const t = useUiT();
  const done = useRef(false);
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      changed && !done.current && currentLocation.pathname !== nextLocation.pathname,
  );
  useEffect(() => {
    if (!changed) return;
    // closing or reloading the tab: the browser asks with its own words
    const ask = (event: BeforeUnloadEvent) => {
      if (!page.leaving && !done.current) event.preventDefault();
    };
    window.addEventListener("beforeunload", ask);
    return () => window.removeEventListener("beforeunload", ask);
  }, [changed]);
  const dialog = (
    <Modal
      open={blocker.state === "blocked"}
      title={t("unsaved.title")}
      okText={t("unsaved.discard")}
      okButtonProps={{ danger: true }}
      cancelText={t("unsaved.keep")}
      onOk={() => blocker.proceed?.()}
      onCancel={() => blocker.reset?.()}
    >
      {t("unsaved.text")}
    </Modal>
  );
  return { dialog, saved: () => void (done.current = true) };
}
