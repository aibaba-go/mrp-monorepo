// Line icons for the menu; decorative, always next to a text or inside a named button.
const PATHS = {
  home: "M3 11 12 3l9 8M5 9.5V21h14V9.5M10 21v-6h4v6",
  members:
    "M9 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6Zm-6 9v-1a6 6 0 0 1 12 0v1M17 5.2a3 3 0 0 1 0 5.6M18 14.5a5 5 0 0 1 3 4.5v1",
  roles: "m12 3 8 4v5c0 5-8 9-8 9s-8-4-8-9V7l8-4Zm-4 9 3 3 5-6",
  company: "M5 21V5l7-2v18M12 8l7 2v11M3 21h18M8 8h1M8 12h1M8 16h1M15.5 13h1M15.5 17h1",
  log: "M6 3h12v18H6zM9 8h6M9 12h6M9 16h4",
  item: "m12 3 8 4.5v9L12 21l-8-4.5v-9L12 3Zm0 9 8-4.5M12 12 4 7.5M12 12v9",
  group: "M3 6h6l2 2h10v11H3z",
  unit: "M3 9h18v7H3zM7 9v3M11 9v4M15 9v3M19 9v0",
  number: "M9 4 7 20M17 4l-2 16M4 9h17M3 15h17",
  customer: "M4 21V8l8-5 8 5v13M9 21v-6h6v6M8 11h1M15 11h1",
  quotation: "M6 3h9l4 4v14H6zM15 3v4h4M9 12h7M9 16h7M9 8h2",
  order: "M6 4h12v17H6zM9 2h6v4H9zM9 12l2 2 4-4M9 17h6",
  inquiry: "M4 5h16v11H9l-5 4zM12 13h.01M10.2 8.6a1.9 1.9 0 1 1 1.8 2.4",
  today: "M4 6h16v14H4zM4 10h16M8 3v4M16 3v4M9 15l2 2 4-4",
  contact:
    "M5 4h14v16H5zM12 12a2 2 0 1 0 0-4 2 2 0 0 0 0 4ZM8.5 17a3.5 3.5 0 0 1 7 0M3 8h2M3 12h2M3 16h2",
  bom: "M4 5h7M8 5v14M8 11h5M8 18h5M16 9h5v4h-5zM16 16h5v4h-5z",
  routing:
    "M5 7a2 2 0 1 0 0-4 2 2 0 0 0 0 4Zm14 14a2 2 0 1 0 0-4 2 2 0 0 0 0 4ZM7 5h8a3 3 0 0 1 0 7H9a3 3 0 0 0 0 7h8",
  center: "M3 21V10l6 4v-4l6 4V6h6v15zM7 17h2M12 17h2M17 17h1",
  rate: "M4 8h13l-3-3M20 16H7l3 3",
  need: "M5 4h14v17H5zM8 9h5M8 13h5M8 17h3M16 8v5M16 16.5h.01",
  shipment: "M2 6h11v10H2zM13 10h4l4 3v3h-8zM6 16v3h3v-3M15 16v3h3v-3",
  feedback: "M4 4h16v12h-8l-5 4v-4H4zM8 8h8M8 12h5",
  production: "M3 20V9l6 4V9l6 4V4h6v16zM7 17h2M12 17h2M17 17h1",
  purchase: "M3 4h3l2 11h10l2-8H7M9 20h.01M17 20h.01",
  vendor:
    "M3 7h11v9H3zM14 10h4l3 3v3h-7M7 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4Zm10 0a2 2 0 1 0 0-4 2 2 0 0 0 0 4Z",
  stock: "M3 20V9l9-5 9 5v11M7 20v-8h10v8M7 16h10",
  lot: "M4 8h16v12H4zM4 8l2-4h12l2 4M10 12h4",
  writeOff: "M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v5M14 11v5",
  movement: "M7 20V5M3 9l4-4 4 4M17 4v15M13 15l4 4 4-4",
  place:
    "M12 21s7-6.2 7-11a7 7 0 1 0-14 0c0 4.8 7 11 7 11ZM12 12.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5Z",
  key: "M8 19a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm3-7 9-9m-4 4 3 3",
  person: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm-8 9v-1a8 8 0 0 1 16 0v1",
  menu: "M4 6h16M4 12h16M4 18h16",
  down: "m6 9 6 6 6-6",
} as const;

export type IconName = keyof typeof PATHS;

export function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  return (
    <svg
      className="anticon"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.6}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <path d={PATHS[name]} />
    </svg>
  );
}
