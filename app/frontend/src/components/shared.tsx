import { Component, useEffect, useState, type ErrorInfo, type ReactNode } from "react";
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

/** Marks fixed repository experiment outputs so they cannot read as live tenant telemetry. */
export function RepositoryEvidenceNotice() {
  return (
    <p className="integrity" role="note">
      <strong>Repository experiment artifact.</strong> This fixed recorded result is loaded from a repository file, not a live run or tenant workload. See the source and protocol links below.
    </p>
  );
}

/** Contains failures from route-level API reads and gives operators a retry path. */
export class WorkbenchErrorBoundary extends Component<
  { children: ReactNode },
  { error: Error | null; retryKey: number }
> {
  state: { error: Error | null; retryKey: number } = { error: null, retryKey: 0 };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidCatch(error: Error, _info: ErrorInfo) {
    console.error("Workbench route failed to render", error);
  }

  private retry = () => this.setState((state) => ({ error: null, retryKey: state.retryKey + 1 }));

  render() {
    if (this.state.error) {
      return <main className="workbench-error" role="alert">
        <p className="eyebrow">Workbench connection issue</p>
        <h1>This view could not load its current data.</h1>
        <p>{this.state.error.message || "The API request failed. Check the Workbench service and retry."}</p>
        <button type="button" onClick={this.retry}>Retry this view</button>
      </main>;
    }
    return <div key={this.state.retryKey}>{this.props.children}</div>;
  }
}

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
