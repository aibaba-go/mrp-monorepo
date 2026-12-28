import { call, type components } from "@mrp/api-client";
import { Loading, PageHeader, QueryView } from "@mrp/ui";
import { useQuery } from "@tanstack/react-query";
import { Button, Table } from "antd";
import { Link, useNavigate, useParams } from "react-router";

import { useT } from "../../i18n";
import { useCompany } from "../../layout/company";
import { NotFoundPage } from "../../layout/OfficeLayout";
import { ACTIONS, resources } from "./permissions";
import { RoleEditor } from "./RoleEditor";
import { roleName } from "./roleName";

type Role = components["schemas"]["RoleDetails"];

function useRoles() {
  const { api, key } = useCompany();
  return useQuery({
    queryKey: key("roles", "all"),
    queryFn: () => call(api.GET("/api/v1/roles")),
  });
}

/** PG-IAM-06: all roles of the company (FR-IAM-19). */
export function RolesPage() {
  const t = useT();
  const { can, path } = useCompany();
  const navigate = useNavigate();
  const roles = useRoles();
  const summary = (role: Role) => {
    if (role.is_administrator) return t("roles.everything");
    const parts = resources
      .map((resource) => {
        const given = ACTIONS.filter((a) => role.permissions.includes(`${resource}:${a}`));
        return given.length
          ? `${t(`resource.${resource}`)}: ${given.map((a) => t(`action.${a}`)).join(", ")}`
          : "";
      })
      .filter(Boolean);
    return parts.join("; ") || t("roles.nothing");
  };
  return (
    <>
      <PageHeader
        title={t("roles")}
        actions={
          can("roles:create") && (
            <Button type="primary" onClick={() => void navigate(path("/settings/roles/new"))}>
              {t("roles.new")}
            </Button>
          )
        }
      />
      <QueryView query={roles}>
        {(rows) => (
          <Table<Role>
            rowKey="id"
            dataSource={rows}
            pagination={false}
            columns={[
              {
                title: t("role"),
                render: (_, role) => (
                  <Link to={path(`/settings/roles/${role.id}`)}>{roleName(t, role)}</Link>
                ),
              },
              { title: t("permissions"), render: (_, role) => summary(role) },
            ]}
          />
        )}
      </QueryView>
    </>
  );
}

export function NewRolePage() {
  return <RoleEditor />;
}

export function RolePage() {
  const { roleId } = useParams();
  const query = useRoles();
  // Never edit what an earlier page has read: saving would undo what others changed since.
  if (!query.isFetchedAfterMount) return <Loading />;
  return (
    <QueryView query={query}>
      {(roles) => {
        const role = roles.find(({ id }) => id === roleId);
        return role ? <RoleEditor key={role.id} role={role} /> : <NotFoundPage />;
      }}
    </QueryView>
  );
}
