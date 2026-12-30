import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { useCompany } from "../layout/company";

/** What the server answers to what is being typed, a moment after the last key; nothing while
 * there is no `question`. `list` is the beginning of the query keys of its records. */
export function useAnswer<Q, A>(
  list: string,
  question: Q | undefined,
  ask: (question: Q) => Promise<A>,
) {
  const { key } = useCompany();
  const text = JSON.stringify(question ?? null);
  const [asked, setAsked] = useState(text);
  useEffect(() => {
    const timer = setTimeout(() => setAsked(text), 300);
    return () => clearTimeout(timer);
  }, [text]);
  const { data, error, isFetching } = useQuery({
    queryKey: key(list, "calculation", asked),
    queryFn: () => ask(JSON.parse(asked) as Q),
    enabled: asked !== "null",
    placeholderData: keepPreviousData,
    staleTime: 0,
  });
  return {
    data: text === "null" ? undefined : data,
    error,
    /** It answers what is in the form now. */
    current: asked === text && !isFetching,
  };
}
