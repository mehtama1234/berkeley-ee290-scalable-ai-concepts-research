export function LimitBadge({ name }: { name: string }) {
  return <span className={"limit " + name}>{name.replaceAll("_", " ")}</span>;
}
