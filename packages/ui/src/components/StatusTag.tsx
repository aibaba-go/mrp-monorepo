import "./StatusTag.css";

/** A state in colour and words (STD-008 §1.3). */
export function StatusTag(props: { tone: "success" | "warning" | "neutral"; children: string }) {
  return <span className={`status-tag status-tag--${props.tone}`}>{props.children}</span>;
}
