import { call, getBackendStatus } from "@mrp/api-client";
import { Loading, PageCrashed, SignOutPage, StatusPage } from "@mrp/ui";
import type { RouteObject } from "react-router";

import { HomePage } from "../features/home";
import { SignInPage } from "../features/identity";
import { VisitPage } from "../features/visit";
import { useT } from "../i18n";
import {
  Allowed,
  CompaniesPage,
  CompanyLayout,
  NotFoundPage,
  OwnAccount,
  PersonLayout,
  SignedIn,
} from "../layout/OfficeLayout";
import { api } from "../services";

const signOut = () => call(api.POST("/api/v1/auth/sign-out"));

function Status() {
  const t = useT();
  return <StatusPage title={t("statusPage.title")} fetchStatus={() => getBackendStatus(api)} />;
}

export const routes: RouteObject[] = [
  {
    errorElement: <PageCrashed />,
    hydrateFallbackElement: <Loading />,
    children: [
      { path: "/status", element: <Status /> },
      { path: "/sign-in", element: <SignInPage /> },
      {
        path: "/forgot-password",
        lazy: async () => {
          const { ForgotPasswordPage } = await import("../features/identity/PasswordResetPages");
          return { element: <ForgotPasswordPage /> };
        },
      },
      {
        path: "/new-password",
        lazy: async () => {
          const { NewPasswordPage } = await import("../features/identity/PasswordResetPages");
          return { element: <NewPasswordPage /> };
        },
      },
      {
        path: "/invitation",
        lazy: async () => {
          const { InvitationPage } = await import("../features/identity/InvitationPage");
          return { element: <InvitationPage /> };
        },
      },
      { path: "/visit", element: <VisitPage /> },
      { path: "/sign-out", element: <SignOutPage signOut={signOut} /> },
      {
        element: <SignedIn />,
        children: [
          {
            element: <PersonLayout />,
            children: [
              {
                errorElement: <PageCrashed />,
                children: [
                  { path: "/", element: <CompaniesPage /> },
                  {
                    path: "/account",
                    lazy: async () => {
                      const { AccountPage } = await import("../features/identity/AccountPage");
                      return {
                        element: (
                          <OwnAccount>
                            <AccountPage />
                          </OwnAccount>
                        ),
                      };
                    },
                  },
                  { path: "*", element: <NotFoundPage /> },
                ],
              },
            ],
          },
          {
            path: "/c/:companyId",
            element: <CompanyLayout />,
            children: [
              {
                errorElement: <PageCrashed />,
                children: [
                  { index: true, element: <HomePage /> },
                  {
                    path: "settings/roles",
                    lazy: async () => {
                      const { RolesPage } = await import("../features/identity/RolesPages");
                      return {
                        element: (
                          <Allowed permission="roles:read">
                            <RolesPage />
                          </Allowed>
                        ),
                      };
                    },
                  },
                  {
                    path: "settings/roles/new",
                    lazy: async () => {
                      const { NewRolePage } = await import("../features/identity/RolesPages");
                      return {
                        element: (
                          <Allowed permission="roles:create">
                            <NewRolePage />
                          </Allowed>
                        ),
                      };
                    },
                  },
                  {
                    path: "settings/roles/:roleId",
                    lazy: async () => {
                      const { RolePage } = await import("../features/identity/RolesPages");
                      return {
                        element: (
                          <Allowed permission="roles:read">
                            <RolePage />
                          </Allowed>
                        ),
                      };
                    },
                  },
                  {
                    path: "settings/log",
                    lazy: async () => {
                      const { LogPage } = await import("../features/history");
                      return {
                        element: (
                          <Allowed permission="members:read">
                            <LogPage />
                          </Allowed>
                        ),
                      };
                    },
                  },
                  {
                    path: "settings/members",
                    lazy: async () => {
                      const { MembersPage } = await import("../features/identity/MembersPage");
                      return {
                        element: (
                          <Allowed permission="members:read">
                            <MembersPage />
                          </Allowed>
                        ),
                      };
                    },
                  },
                  { path: "*", element: <NotFoundPage /> },
                ],
              },
            ],
          },
        ],
      },
    ],
  },
];
