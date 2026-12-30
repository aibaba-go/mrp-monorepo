import { call, getBackendStatus } from "@mrp/api-client";
import { Loading, PageCrashed, SignOutPage, StatusPage } from "@mrp/ui";
import type { ComponentType } from "react";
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

/** A page of a company, loaded when it is opened. */
const guarded = (
  path: string,
  permission: string,
  load: () => Promise<ComponentType>,
): RouteObject => ({
  path,
  lazy: async () => {
    const Page = await load();
    return {
      element: (
        <Allowed permission={permission}>
          <Page />
        </Allowed>
      ),
    };
  },
});

const identity = {
  members: () => import("../features/identity/MembersPage"),
  roles: () => import("../features/identity/RolesPages"),
};
const items = () => import("../features/items");
const costing = () => import("../features/costing");
const crm = () => import("../features/crm");
const inventory = () => import("../features/inventory");
const imports = () => import("../features/imports");
const purchasing = () => import("../features/purchasing");
const production = () => import("../features/production");
const shipping = () => import("../features/shipping");
const feedback = () => import("../features/feedback");
const recipes = () => import("../features/recipes");

/** With the same permissions as in layout/menu.ts. */
const companyPages: RouteObject[] = [
  guarded("items", "items:read", async () => (await items()).ItemsPage),
  guarded("items/new", "items:create", async () => (await items()).NewItemPage),
  guarded("items/groups", "items:read", async () => (await items()).GroupsPage),
  guarded("items/units", "items:read", async () => (await items()).UnitsPage),
  guarded("items/:itemId", "items:read", async () => (await items()).ItemPage),
  guarded("customers", "customers:read", async () => (await crm()).CustomersPage),
  guarded("customers/today", "customers:read", async () => (await crm()).TodayPage),
  guarded("customers/contacts", "customers:read", async () => (await crm()).ContactsPage),
  guarded("customers/new", "customers:create", async () => (await crm()).NewCustomerPage),
  guarded("customers/:customerId", "customers:read", async () => (await crm()).CustomerPage),
  guarded("inquiries", "inquiries:read", async () => (await crm()).InquiriesPage),
  guarded("inquiries/new", "inquiries:create", async () => (await crm()).NewInquiryPage),
  guarded("inquiries/:inquiryId", "inquiries:read", async () => (await crm()).InquiryPage),
  guarded("quotations", "quotations:read", async () => (await crm()).QuotationsPage),
  guarded("quotations/:quotationId", "quotations:read", async () => (await crm()).QuotationPage),
  guarded("customer-orders", "customer_orders:read", async () => (await crm()).OrdersPage),
  guarded("customer-orders/:orderId", "customer_orders:read", async () => (await crm()).OrderPage),
  { path: "import/:kind", lazy: async () => ({ Component: (await imports()).NewImportPage }) },
  { path: "import/:kind/:jobId", lazy: async () => ({ Component: (await imports()).ImportPage }) },
  guarded("boms", "boms:read", async () => (await recipes()).BomsPage),
  guarded("boms/new", "boms:create", async () => (await recipes()).NewBomPage),
  guarded("boms/:recipeId", "boms:read", async () => (await recipes()).BomPage),
  guarded("routings", "routings:read", async () => (await recipes()).RoutingsPage),
  guarded("routings/new", "routings:create", async () => (await recipes()).NewRoutingPage),
  guarded("routings/:recipeId", "routings:read", async () => (await recipes()).RoutingPage),
  guarded("work-centers", "work_centers:read", async () => (await recipes()).WorkCentersPage),
  guarded(
    "manufacturing-orders",
    "manufacturing_orders:read",
    async () => (await production()).ProductionsPage,
  ),
  guarded(
    "manufacturing-orders/new",
    "manufacturing_orders:create",
    async () => (await production()).NewProductionPage,
  ),
  guarded(
    "manufacturing-orders/:orderId",
    "manufacturing_orders:read",
    async () => (await production()).ProductionPage,
  ),
  guarded("shipments", "shipments:read", async () => (await shipping()).ShipmentsPage),
  guarded("shipments/new", "shipments:create", async () => (await shipping()).NewShipmentPage),
  guarded("shipments/:shipmentId", "shipments:read", async () => (await shipping()).ShipmentPage),
  guarded("feedback", "feedback:read", async () => (await feedback()).FeedbackListPage),
  guarded("feedback/:feedbackId", "feedback:read", async () => (await feedback()).FeedbackPage),
  guarded("stock", "stock:read", async () => (await inventory()).StockPage),
  guarded("lots", "stock:read", async () => (await inventory()).LotsPage),
  guarded("lots/:lotId", "stock:read", async () => (await inventory()).LotPage),
  guarded("write-offs", "stock:read", async () => (await inventory()).WriteOffsPage),
  guarded("stock-movement", "costs:read", async () => (await inventory()).MovementPage),
  guarded("locations", "stock:read", async () => (await inventory()).LocationsPage),
  guarded(
    "requirements",
    "purchase_orders:read",
    async () => (await purchasing()).RequirementsPage,
  ),
  guarded(
    "purchase-orders",
    "purchase_orders:read",
    async () => (await purchasing()).PurchasesPage,
  ),
  guarded(
    "purchase-orders/:orderId",
    "purchase_orders:read",
    async () => (await purchasing()).PurchasePage,
  ),
  guarded("vendors", "vendors:read", async () => (await purchasing()).VendorsPage),
  guarded("vendors/new", "vendors:create", async () => (await purchasing()).NewVendorPage),
  guarded("vendors/:vendorId", "vendors:read", async () => (await purchasing()).VendorPage),
  guarded("exchange-rates", "costs:read", async () => (await costing()).RatesPage),
  guarded("settings/members", "members:read", async () => (await identity.members()).MembersPage),
  guarded("settings/roles", "roles:read", async () => (await identity.roles()).RolesPage),
  guarded("settings/roles/new", "roles:create", async () => (await identity.roles()).NewRolePage),
  guarded("settings/roles/:roleId", "roles:read", async () => (await identity.roles()).RolePage),
  guarded(
    "settings/company",
    "settings:read",
    async () => (await import("../features/settings")).CompanySettingsPage,
  ),
  guarded(
    "settings/numbers",
    "settings:read",
    async () => (await import("../features/settings")).NumbersPage,
  ),
  guarded(
    "settings/log",
    "members:read",
    async () => (await import("../features/history")).LogPage,
  ),
];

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
                  ...companyPages,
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
