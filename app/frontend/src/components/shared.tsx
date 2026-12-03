import { useEffect, useState } from "react";
export const label = (s: string) => s.replaceAll("_", " ");
export const pretty = (n: number) =>
  n.toLocaleString("en-US", {
    maximumFractionDigits: 2,
    notation: Math.abs(n) >= 1e9 ? "scientific" : "standard",
  });
export function useResult<T>(
  load: () => Promise<T>,
  deps: React.DependencyList,
) {
  const [value, set] = useState<T>(),
    [error, fail] = useState("");
  useEffect(() => {
    let active = true;
    fail("");
    load()
      .then((v) => {
        if (active) set(v);
      })
      .catch((e) => {
        if (active) fail(String(e));
      });
    return () => {
      active = false;
    };
  }, deps);
  if (error) throw Error(error);
  return value;
}
export { LimitBadge } from "./LimitBadge";
export function Title({
  section,
  title,
  children,
}: {
  section: string;
  title: string;
  children?: React.ReactNode;
}) {
  return (
    <header className="title">
      <small>{section}</small>
      <h1>{title}</h1>
      {children}
    </header>
  );
}
export function TextFields({ values }: { values: Record<string, string> }) {
  return (
    <dl>
      {Object.entries(values).map(([k, v]) => (
        <div key={k}>
          <dt>{label(k)}</dt>
          <dd>{v}</dd>
        </div>
      ))}
    </dl>
  );
}
