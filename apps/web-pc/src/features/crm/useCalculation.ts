import { call } from "@mrp/api-client";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { useCompany } from "../../layout/company";
import { isDecimal, isPercent, plainNumber } from "../../components/quantities";
import type { Calculation, QuotationValues } from "./quotationFields";

type Typed = Partial<Pick<QuotationValues, "currency" | "discount" | "tax_rate" | "lines">>;

/** What the server is asked; nothing while there is something that is not a number. */
function questionOf({ currency, discount, tax_rate, lines }: Typed, markup: string) {
  if (!currency || !lines?.length) return undefined;
  const percent = (text?: string) => plainNumber(text ?? "") || "0";
  const question = {
    currency,
    discount: percent(discount),
    tax_rate: percent(tax_rate),
    markup: isPercent(markup, 1000) ? plainNumber(markup) : null,
    lines: lines.map((line) => ({
      item_id: line?.item_id ?? null,
      discount: percent(line?.discount),
      prices: (line?.prices ?? []).map((one) => ({
        quantity: plainNumber(one?.quantity ?? ""),
        price: isDecimal(one?.price) ? plainNumber(one.price) : null,
      })),
    })),
  };
  const fine =
    [question, ...question.lines].every((one) => isPercent(one.discount)) &&
    isPercent(question.tax_rate) &&
    question.lines.every(({ prices }) =>
      prices.every(({ quantity }) => isDecimal(quantity) && Number(quantity) > 0),
    );
  return fine ? question : undefined;
}

/** Sums, and for those who may see them costs, of what is being typed (FR-INQ-10, 11). The
 * formulas are on the server only (STD-006 §3). */
export function useCalculation(typed: Typed, markup: string) {
  const { api, key } = useCompany();
  const text = JSON.stringify(questionOf(typed, markup) ?? null);
  const [asked, setAsked] = useState(text);
  useEffect(() => {
    const timer = setTimeout(() => setAsked(text), 300);
    return () => clearTimeout(timer);
  }, [text]);
  const { data, error, isFetching } = useQuery({
    queryKey: key("quotations", "calculation", asked),
    queryFn: () => {
      const body = JSON.parse(asked) as NonNullable<ReturnType<typeof questionOf>>;
      return call(api.POST("/api/v1/quotations/calculate", { body }));
    },
    enabled: asked !== "null",
    placeholderData: (before: Calculation | undefined) => before,
    staleTime: 0,
  });
  // while the next answer is on its way the last one stays, if it has the same lines
  const fits =
    text !== "null" &&
    data?.lines.length === typed.lines?.length &&
    data?.lines.every(({ prices }, n) => prices.length === typed.lines?.[n]?.prices?.length);
  /** It answers what is in the form now. */
  const current = Boolean(fits) && asked === text && !isFetching;
  return { result: fits ? data : undefined, current, error };
}
