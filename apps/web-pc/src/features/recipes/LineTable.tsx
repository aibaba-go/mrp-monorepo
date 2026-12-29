import { useDecimal } from "@mrp/ui";

/** The lines of a BOM to read: of a version, or of somebody else after a conflict. */
export function LineTable(props: {
  lines: {
    item_id?: string;
    quantity: string;
    sub_unit?: string | null;
    notes?: string | null;
  }[];
  parts: Map<string, { code: string; name: string; unit_name: string }>;
}) {
  const decimal = useDecimal();
  return (
    <ol className="recipe-lines">
      {props.lines.map(({ item_id, quantity, sub_unit, notes }, index) => {
        const part = props.parts.get(item_id ?? "");
        return (
          <li key={index}>
            {decimal(quantity)} {sub_unit || part?.unit_name} – {part?.code} {part?.name}
            {notes && <em> ({notes})</em>}
          </li>
        );
      })}
    </ol>
  );
}
