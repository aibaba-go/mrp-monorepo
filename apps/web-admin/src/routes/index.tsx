import { call, getBackendStatus } from "@mrp/api-client";
import { Loading, PageCrashed, SignOutPage, StatusPage } from "@mrp/ui";
import type { RouteObject } from "react-router";

import { CompaniesPage, PasswordResetPage, SignInPage } from "../features/platform";
import { useT } from "../i18n";
import { AdminLayout, NotFoundPage } from "../layout/AdminLayout";
import { api } from "../services";

const signOut = () => call(api.POST("/api/v1/admin/auth/sign-out"));

function Status() {
  const t = useT();
  return <StatusPage title={t("title")} fetchStatus={() => getBackendStatus(api)} />;
}

export const routes: RouteObject[] = [
  {
    errorElement: <PageCrashed />,
    hydrateFallbackElement: <Loading />,
    children: [
      { path: "/status", element: <Status /> },
      { path: "/sign-in", element: <SignInPage /> },
      { path: "/sign-out", element: <SignOutPage signOut={signOut} /> },
      {
        element: <AdminLayout />,
        children: [
          { path: "/", element: <CompaniesPage /> },
          { path: "/password-reset", element: <PasswordResetPage /> },
          { path: "*", element: <NotFoundPage /> },
        ],
      },
    ],
  },
];
