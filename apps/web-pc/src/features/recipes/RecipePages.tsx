import { call } from "@mrp/api-client";
import { Loading, QueryView } from "@mrp/ui";
import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { useParams, useSearchParams } from "react-router";

import { useCompany } from "../../layout/company";
import { BomEditor } from "./BomEditor";
import type { Bom, Center, Item, Routing } from "./fields";
import { useCenters, useItem } from "./queries";
import { RoutingEditor } from "./RoutingEditor";

/** As it is now. Never edit what an earlier page has read: it may be out of date. */
function WithBom({ id, children }: { id: string; children: (bom: Bom) => ReactNode }) {
  const { api, key } = useCompany();
  const query = useQuery({
    queryKey: key("boms", "one", id),
    queryFn: () => call(api.GET("/api/v1/boms/{bom_id}", { params: { path: { bom_id: id } } })),
  });
  if (!query.isFetchedAfterMount) return <Loading />;
  return <QueryView query={query}>{children}</QueryView>;
}

function WithRouting(props: { id: string; children: (routing: Routing) => ReactNode }) {
  const { api, key } = useCompany();
  const query = useQuery({
    queryKey: key("routings", "one", props.id),
    queryFn: () =>
      call(
        api.GET("/api/v1/routings/{routing_id}", { params: { path: { routing_id: props.id } } }),
      ),
  });
  if (!query.isFetchedAfterMount) return <Loading />;
  return <QueryView query={query}>{props.children}</QueryView>;
}

function WithItem({ id, children }: { id: string; children: (item: Item) => ReactNode }) {
  return <QueryView query={useItem(id)}>{children}</QueryView>;
}

/** All work centers; for people who may not see them those of the routing, which has the names. */
function WithCenters(props: { of?: Routing; children: (centers: Center[]) => ReactNode }) {
  const { can } = useCompany();
  if (props.of && !can("work_centers:read"))
    return props.children(
      props.of.operations.map(({ work_center_id: id, work_center_name: name, kind }) => ({
        ...{ id, name, kind, code: "", version: 0 },
      })),
    );
  return <AllCenters>{props.children}</AllCenters>;
}

const AllCenters = ({ children }: { children: (centers: Center[]) => ReactNode }) => (
  <QueryView query={useCenters()}>{children}</QueryView>
);

/** `?copy=` names the one to begin with, `?item=` the product. */
function useBeginning() {
  const [params] = useSearchParams();
  return { copy: params.get("copy"), item: params.get("item") };
}

export function BomPage() {
  const { recipeId = "" } = useParams();
  return (
    <WithBom key={recipeId} id={recipeId}>
      {(bom) => <BomEditor bom={bom} />}
    </WithBom>
  );
}

export function NewBomPage() {
  const { copy, item } = useBeginning();
  if (copy)
    return (
      <WithBom key={copy} id={copy}>
        {(original) => <BomEditor original={original} />}
      </WithBom>
    );
  if (item)
    return (
      <WithItem key={item} id={item}>
        {(product) => <BomEditor item={product} />}
      </WithItem>
    );
  return <BomEditor />;
}

export function RoutingPage() {
  const { recipeId = "" } = useParams();
  return (
    <WithRouting key={recipeId} id={recipeId}>
      {(routing) => (
        <WithCenters of={routing}>
          {(centers) => <RoutingEditor routing={routing} centers={centers} />}
        </WithCenters>
      )}
    </WithRouting>
  );
}

export function NewRoutingPage() {
  const { copy, item } = useBeginning();
  const editor = (begin: { original?: Routing; item?: Item }) => (
    <WithCenters of={begin.original}>
      {(centers) => <RoutingEditor {...begin} centers={centers} />}
    </WithCenters>
  );
  if (copy)
    return (
      <WithRouting key={copy} id={copy}>
        {(original) => editor({ original })}
      </WithRouting>
    );
  if (item)
    return (
      <WithItem key={item} id={item}>
        {(product) => editor({ item: product })}
      </WithItem>
    );
  return editor({});
}
