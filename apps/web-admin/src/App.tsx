import { AppProviders } from "@mrp/ui";

import { HomePage } from "./features/home";

export function App() {
  return (
    <AppProviders>
      <HomePage />
    </AppProviders>
  );
}
