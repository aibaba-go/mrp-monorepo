import { createUseT, type Catalog } from "@mrp/ui";

const en = {
  "home.title": "MRP platform administration",
};

export const catalog: Catalog<keyof typeof en> = {
  en,
  th: {
    "home.title": "ผู้ดูแลแพลตฟอร์ม MRP",
  },
  zh: {
    "home.title": "MRP 平台后台",
  },
};

export const useT = createUseT(catalog);
