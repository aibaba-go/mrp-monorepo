import { createUseT, type Catalog } from "@mrp/ui";

const en = {
  actions: "Actions",
  administrator: "First administrator",
  "administrator.email": "Email of the administrator",
  "administrator.joined": "Joined",
  "administrator.waiting": "Not joined yet",
  companies: "Companies",
  "companies.none": "There are no companies yet",
  create: "Open company",
  "create.name": "Company name",
  "create.title": "Open a new company",
  invite: "New invitation",
  "invite.text": "The earlier link of this company stops working.",
  "invite.title": "New invitation for {name}",
  "link.notSent": "No email was sent. Copy this link and send it to {email} yourself.",
  "link.sent": "An email with this link was sent to {email}.",
  "link.title": "Invitation link of the administrator",
  "link.valid": "The link works once, for 7 days.",
  name: "Name",
  notFound: "This page does not exist",
  opened: "Opened",
  required: "Fill in this field.",
  reset: "Password reset",
  "reset.check": "First make sure who is asking",
  "reset.checkHint":
    "Whoever has this link can take over the account. Give it only to the person themselves. It works once, for 60 minutes.",
  "reset.create": "Create link",
  "reset.email": "Email of the account",
  "reset.give": "Only for {email}. It works once, for 60 minutes. No email was sent.",
  "reset.link": "Link to set a new password",
  "reset.nobody": "There is no account with this email.",
  resume: "Resume",
  "resume.text": "All active members can use the company again at once.",
  "resume.title": "Resume {name}?",
  status: "Status",
  "status.active": "Active",
  "status.stockDiffers": "Stock has differences",
  "status.suspended": "Suspended",
  suspend: "Suspend",
  "suspend.text":
    "No member of this company can use it any longer, from this moment. All data stays, and you can resume it later.",
  "suspend.title": "Suspend {name}?",
  title: "MRP platform administration",
  username: "User name",
  visit: "Enter",
  "visit.hint": "Opens this company in a new tab. The company can see in its action log what you do.",
};

/** Thai and Chinese follow later; until then English is shown (FR-PLAT-06). */
export const catalog: Catalog<keyof typeof en> = {
  en,
  th: { title: "ผู้ดูแลแพลตฟอร์ม MRP" },
  zh: { title: "MRP 平台后台" },
};

export const useT = createUseT(catalog);
