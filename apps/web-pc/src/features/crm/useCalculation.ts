import { call, type components } from "@mrp/api-client";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { useCompany } from "../../layout/company";
import { isDecimal, isPercent, plainNumber } from "../../components/quantities";
import type { OrderValues } from "./orderFields";
import type { Calculation, QuotationValues } from "./quotationFields";

type Typed = Partial<Pick<QuotationValues, "currency" | "discount" | "tax_rate" | "lines">>;
type TypedOrder = Partial<Pick<OrderValues, "currency" | "discount" | "tax_rate" | "lines">>;
type OrderSums = components["schemas"]["OrderCalculation"];

const percent = (text?: string) => plainNumber(text ?? "") || "0";
const isQuantity = (text: string) => isDecimal(text) && Number(text) > 0;

/** What the server is asked; nothing while there is something that is not a number. */
function questionOf({ currency, discount, tax_rate, lines }: Typed, markup: string) {
  if (!currency || !lines?.length) return undefined;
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
    question.lines.every(({ prices }) => prices.every(({ quantity }) => isQuantity(quantity)));
  return fine ? question : undefined;
}

function questionOfOrder({ currency, discount, tax_rate, lines }: TypedOrder) {
  if (!currency || !lines?.length) return undefined;
  const question = {
    ...{ currency, discount: percent(discount), tax_rate: percent(tax_rate) },
    lines: lines.map((line) => ({
      quantity: plainNumber(line?.quantity ?? ""),
      price: isDecimal(line?.price) ? plainNumber(line.price) : null,
      discount: percent(line?.discount),
    })),
  };
  const fine =
    [question, ...question.lines].every((one) => isPercent(one.discount)) &&
    isPercent(question.tax_rate) &&
    question.lines.every(({ quantity }) => isQuantity(quantity));
  return fine ? question : undefined;
}

/** What the server answers to what is being typed, a moment after the last key. */
function useAnswer<Q, A>(list: string, question: Q | undefined, ask: (question: Q) => Promise<A>) {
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

/** Sums, and for those who may see them costs, of what is being typed (FR-INQ-10, 11). The
 * formulas are on the server only (STD-006 §3). */
export function useCalculation(typed: Typed, markup: string) {
  const { api } = useCompany();
  const { data, error, current } = useAnswer(
    "quotations",
    questionOf(typed, markup),
    (body): Promise<Calculation> => call(api.POST("/api/v1/quotations/calculate", { body })),
  );
  // while the next answer is on its way the last one stays, if it has the same lines
  const fits =
    data?.lines.length === typed.lines?.length &&
    data?.lines.every(({ prices }, n) => prices.length === typed.lines?.[n]?.prices?.length);
  return { result: fits ? data : undefined, current: Boolean(fits) && current, error };
}

/** The same for an order (FR-SAL-03). */
export function useOrderSums(typed: TypedOrder) {
  const { api } = useCompany();
  const { data, error } = useAnswer(
    "customer-orders",
    questionOfOrder(typed),
    (body): Promise<OrderSums> => call(api.POST("/api/v1/customer-orders/calculate", { body })),
  );
  const fits = data?.amounts.length === typed.lines?.length;
  return { result: fits ? data : undefined, error };
}
