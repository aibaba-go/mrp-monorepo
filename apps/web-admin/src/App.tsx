import { AppProviders } from "@mrp/ui";
import { createBrowserRouter, RouterProvider } from "react-router";

import { routes } from "./routes";

const router = createBrowserRouter(routes);

export function App() {
  return (
    <AppProviders>
      <RouterProvider router={router} />
    </AppProviders>
  );
}
