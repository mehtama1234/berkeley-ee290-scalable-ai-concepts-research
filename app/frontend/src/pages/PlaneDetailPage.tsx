import type { Vision, Findings, Paper, Lab } from "../api/types";
import { href } from "../api/client";
import { Title, LimitBadge } from "../components/shared";
import { RlvrScheduler } from "../components/RlvrScheduler";
import { HarnessCompaction } from "../components/HarnessCompaction";
export function PlaneDetailPage({
  id,
  vision,
  findings,
  papers,
  labs,
}: {
  id?: string;
  vision: Vision;
  findings: Findings;
  papers: Paper[];
  labs: Record<string, Lab>;
}) {
  const plane = vision.planes.find((p) => p.id === id) ?? vision.planes[0];
  const ids = plane.lab_ids.map((l) => l.slice(0, 5)),
    related = findings.contradictions.filter((c) =>
      ids.some((id) => c.reality.includes(id)),
    );
  const contracts = vision.handoffs.filter((e) =>
    [e.from_plane, e.to_plane].includes(plane.id),
  );
  return (
    <>
      <Title section={"Product planes / " + plane.order} title={plane.name}>
        <p>{plane.north_star}</p>
      </Title>
      <nav className="controls">
        {vision.planes.map((p) => (
          <a key={p.id} href={href("/planes/" + p.id)}>
            Plane {p.order}
          </a>
        ))}
      </nav>
      <section>
        <h2>01 · The physical wall</h2>
        {plane.fundamental_limits.map((s) => (
          <LimitBadge key={s} name={s} />
        ))}
        {ids.map((id) => (
          <p key={id}>{labs[id].report.takeaway}</p>
        ))}
      </section>
      <section>
        <h2>02 · Why naive shortcuts fail</h2>
        {related.map((c) => (
          <details key={c.title}>
            <summary>{c.title}</summary>
            {c.reality}
            <p>{c.rule}</p>
          </details>
        ))}
      </section>
      <section>
        <h2>03 · SOTA mechanism & backend topology</h2>
        <ul>
          {plane.sota_stack.map((s) => (
            <li key={s}>{s}</li>
          ))}
        </ul>
        {contracts.map((e) => (
          <div className="contract" key={e.from_plane + e.to_plane}>
            <a href={href("/planes/" + e.from_plane)}>
              {vision.planes.find((p) => p.id === e.from_plane)?.name}
            </a>{" "}
            →{" "}
            <a href={href("/planes/" + e.to_plane)}>
              {vision.planes.find((p) => p.id === e.to_plane)?.name}
            </a>
            <p>{e.mechanism}</p>
          </div>
        ))}
      </section>
      <section>
        <h2>04 · North-star KPIs & kill criteria</h2>
        <ul>
          {plane.kpis.map((k) => (
            <li key={k}>{k}</li>
          ))}
        </ul>
        <h3>Kill criterion</h3>
        <p>{plane.kill_criterion}</p>
        <h3>Linked research</h3>
        {papers
          .filter((p) => p.product_plane === plane.id)
          .map((p) => (
            <p key={p.id}>
              <a href={p.url}>{p.title}</a>
            </p>
          ))}
        {ids.map((id) => (
          <p key={id}>
            <a href={href("/lab?id=" + id)}>
              {id} · {labs[id].report.topic}
            </a>
          </p>
        ))}
      </section>
      {plane.id === "plane-3-rollout-posttraining-studio" && <RlvrScheduler />}
      {plane.id === "plane-5-verified-harness-security-os" && (
        <HarnessCompaction />
      )}
    </>
  );
}
