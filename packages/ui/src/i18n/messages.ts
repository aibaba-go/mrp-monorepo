import { createUseT, type Catalog } from "./catalog";

const en = {
  language: "Language",
  retry: "Retry",
  "status.checking": "Checking the system…",
  "status.ok": "The system is running",
  "status.unavailable": "The system is not available right now",
  "status.unavailableHint":
    "The server answered, but it cannot process requests. Try again in a moment.",
  "status.unreachable": "Cannot reach the server",
  "status.unreachableHint": "Check your internet connection, then try again.",
  "status.version": "Version {version}",
  cancel: "Cancel",
  close: "Close",
  copied: "Copied",
  copy: "Copy",
  crashed: "This page could not be loaded",
  crashedHint: "Check your internet connection, then try again.",
  copyByHand: "The link is selected. Copy it with Ctrl+C.",
  emailWrong: "This is not an email address.",
  link: "Link",
  linkOnce: "This link is shown only now. After closing you cannot see it again.",
  loading: "Loading",
  menu: "Menu",
  "menu.close": "Collapse the menu",
  "menu.open": "Expand the menu",
  noPermission: "You do not have the right to open this page",
  noPermissionHint: "Ask an administrator of your company if you need it.",
  password: "Password",
  problemNumber: "Problem number for support: {id}",
  required: "Fill in this field.",
  sessionEnded: "Sign in to continue",
  sessionEndedHint: "Your session has ended. After signing in you continue on this page.",
  signIn: "Sign in",
  signOut: "Sign out",
  skip: "Skip to the page",
  "unsaved.discard": "Discard changes",
  "unsaved.keep": "Keep editing",
  "unsaved.text": "What you entered here is not saved.",
  "unsaved.title": "Leave without saving?",
};

/** Texts of the shared components. */
export const uiCatalog: Catalog<keyof typeof en> = {
  en,
  th: {
    language: "ภาษา",
    retry: "ลองอีกครั้ง",
    "status.checking": "กำลังตรวจสอบระบบ…",
    "status.ok": "ระบบทำงานปกติ",
    "status.unavailable": "ระบบยังไม่พร้อมใช้งานในขณะนี้",
    "status.unavailableHint":
      "เซิร์ฟเวอร์ตอบกลับแล้ว แต่ยังประมวลผลคำขอไม่ได้ โปรดลองอีกครั้งในอีกสักครู่",
    "status.unreachable": "ติดต่อเซิร์ฟเวอร์ไม่ได้",
    "status.unreachableHint": "โปรดตรวจสอบการเชื่อมต่ออินเทอร์เน็ต แล้วลองอีกครั้ง",
    "status.version": "เวอร์ชัน {version}",
  },
  zh: {
    language: "语言",
    retry: "重试",
    "status.checking": "正在检查系统…",
    "status.ok": "系统运行正常",
    "status.unavailable": "系统暂时不可用",
    "status.unavailableHint": "服务器有响应，但无法处理请求。请稍后重试。",
    "status.unreachable": "无法连接服务器",
    "status.unreachableHint": "请检查网络连接，然后重试。",
    "status.version": "版本 {version}",
  },
};

export const useUiT = createUseT(uiCatalog);
