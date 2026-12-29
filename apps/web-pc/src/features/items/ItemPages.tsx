import { call } from "@mrp/api-client";
import { Loading, QueryView } from "@mrp/ui";
import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { useParams, useSearchParams } from "react-router";

import { useCompany } from "../../layout/company";
import type { Group, Item, Unit } from "./fields";
import { ItemEditor } from "./ItemEditor";
import { useGroups, useUnits } from "./queries";

/** An item as it is now. Never edit what an earlier page has read: it may be out of date. */
function WithItem({ id, children }: { id: string; children: (item: Item) => ReactNode }) {
  const { api, key } = useCompany();
  const query = useQuery({
    queryKey: key("items", "one", id),
    queryFn: () =>
      call(api.GET("/api/v1/items/{item_id}", { params: { path: { item_id: id } } })),
  });
  if (!query.isFetchedAfterMount) return <Loading />;
  return <QueryView query={query}>{children}</QueryView>;
}

function WithChoices(props: { children: (groups: Group[], units: Unit[]) => ReactNode }) {
  const [groups, units] = [useGroups(), useUnits()];
  return (
    <QueryView query={groups}>
      {(found) => <QueryView query={units}>{(all) => props.children(found, all)}</QueryView>}
    </QueryView>
  );
}

/** PG-ITM-02, new; `?copy=` names the item to begin with (FR-ITM-09). */
export function NewItemPage() {
  const copied = useSearchParams()[0].get("copy");
  const editor = (original?: Item) => (
    <WithChoices>
      {(groups, units) => <ItemEditor original={original} groups={groups} units={units} />}
    </WithChoices>
  );
  return copied ? (
    <WithItem key={copied} id={copied}>
      {editor}
    </WithItem>
  ) : (
    editor()
  );
}

/** PG-ITM-02 */
export function ItemPage() {
  const { itemId = "" } = useParams();
  return (
    <WithItem key={itemId} id={itemId}>
      {(item) => (
        <WithChoices>
          {(groups, units) => <ItemEditor item={item} groups={groups} units={units} />}
        </WithChoices>
      )}
    </WithItem>
  );
}
