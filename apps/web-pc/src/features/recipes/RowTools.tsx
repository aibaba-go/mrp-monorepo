import { Button } from "antd";

import { useT } from "../../i18n";

/** Up, down and remove for one line of a form. */
export function RowTools(props: {
  index: number;
  count: number;
  move: (from: number, to: number) => void;
  remove: (index: number) => void;
}) {
  const { index, count, move, remove } = props;
  const t = useT();
  const n = index + 1;
  return (
    <div className="recipe-line__tools">
      <Button
        type="text"
        size="small"
        aria-label={t("line.up", { n })}
        disabled={index === 0}
        onClick={() => move(index, index - 1)}
      >
        ↑
      </Button>
      <Button
        type="text"
        size="small"
        aria-label={t("line.down", { n })}
        disabled={index === count - 1}
        onClick={() => move(index, index + 1)}
      >
        ↓
      </Button>
      <Button
        type="text"
        size="small"
        aria-label={t("line.remove", { n })}
        onClick={() => remove(index)}
      >
        ×
      </Button>
    </div>
  );
}
