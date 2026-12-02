import type { Alert } from "../api/types";
export function BreakpointBanner({ alerts }: { alerts: Alert[] }) {
  return (
    <aside role="status" className="alert">
      <h3>Breakpoint tripped</h3>
      {alerts.map((a) => (
        <p key={a.code}>{a.message}</p>
      ))}
    </aside>
  );
}
