import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router";

import { useListState } from "./useListState";

it("AC-COM-35 a second press before the page has followed the first keeps both", () => {
  const wrapper = ({ children }: { children: ReactNode }) => (
    <MemoryRouter initialEntries={["/items?q=table&page=3"]}>{children}</MemoryRouter>
  );
  const { result } = renderHook(() => useListState(["q"] as const), { wrapper });
  expect(result.current.filters).toEqual({ q: "table" });
  const seen = result.current;
  act(() => {
    seen.clear();
    seen.sortBy("name");
  });
  expect(result.current).toMatchObject({ filters: {}, page: 1, sort: "name" });
  act(() => result.current.filter({ q: "leg" }));
  expect(result.current).toMatchObject({ filters: { q: "leg" }, sort: "name" });
});
