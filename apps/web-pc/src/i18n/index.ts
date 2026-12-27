import { createUseT, type Catalog } from "@mrp/ui";

const en = {
  "home.title": "MRP",
};

export const catalog: Catalog<keyof typeof en> = {
  en,
  th: {
    "home.title": "MRP",
  },
  zh: {
    "home.title": "MRP",
  },
};

export const useT = createUseT(catalog);
