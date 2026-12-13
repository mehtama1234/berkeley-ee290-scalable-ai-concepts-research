import type { CSSProperties } from "react";
import type { Vision, Findings, Paper, Lab } from "../api/types";
import { href } from "../api/client";
import { Title, LimitBadge, label } from "../components/shared";
import { RlvrScheduler } from "../components/RlvrScheduler";
import { HarnessCompaction } from "../components/HarnessCompaction";

interface PlaneAtlasMeta {
  deepWhyQuestion: string;
  plainSummary: string;
  courseUnit: string;
  topics: string[];
  implementations: {
    path: string;
    role: string;
    scope: string;
  }[];
}

const PLANE_ATLAS: Record<string, PlaneAtlasMeta> = {
  "plane-1-silicon-aware-runtime": {
    deepWhyQuestion: "Why does a fast chip sit waiting?",
    plainSummary:
      "Accelerators run arithmetic much faster than main GPU memory can deliver weights and attention scores. At small batch sizes or long contexts, math units sit idle unless data stays in fast on-chip SRAM, expert buckets align to hardware tiles, and key-value caches are compressed.",
    courseUnit: "Unit 1 & Unit 2 · Roofline IO, Kernel Tiling & Latent KV",
    topics: [
      "Roofline ridge point (295.2 FLOP/byte on H100)",
      "HBM vs. on-chip SRAM bandwidth",
      "FlashAttention online-softmax tiling",
      "MoE grouped-GEMM padding waste",
      "SonicMoE tile-aware token rounding & IO overlap",
      "Multi-Head Latent Attention (MLA) & hybrid KV compression",
    ],
    implementations: [
      {
        path: "labs/lab01_roofline_io_and_kernel_tiling.py",
        role: "Roofline utilization, 32K attention HBM traffic, and grouped-GEMM padding model",
        scope: "Zero-GPU deterministic lab",
      },
      {
        path: "labs/lab02_moe_latent_kv_and_sparse_long_context.py",
        role: "MHA vs. GQA vs. MLA vs. hybrid KV memory and MoE routing skew model",
        scope: "Zero-GPU deterministic lab",
      },
      {
        path: "labs/lab10_sonicmoe_io_tile_roofline.py",
        role: "SonicMoE tile-aware rounding and activation memory reduction model",
        scope: "Zero-GPU deterministic lab",
      },
      {
        path: "labs/lab11_deepseek_v3_mla_moe_fp8.py",
        role: "DeepSeek-V3 MLA compression and auxiliary-loss-free load balancing model",
        scope: "Zero-GPU deterministic lab",
      },
    ],
  },
  "plane-2-lifecycle-training-fabric": {
    deepWhyQuestion:
      "Why can more machines slow training down, and why do teams train smaller models for longer?",
    plainSummary:
      "Splitting one layer across slow inter-node links stalls on network wait, and small microbatch counts leave pipeline stages empty. Meanwhile, sizing a model only for training FLOPs ignores trillions of later serving tokens, repeated data loses marginal value, and scalar optimizers stall on flat curvature directions.",
    courseUnit: "Unit 3 & Unit 4 · 5D Parallelism, Lifecycle Scaling & Matrix Optimizers",
    topics: [
      "16-byte/param static training state & FSDP/ZeRO sharding",
      "Intra-node NVLink TP vs. inter-node InfiniBand cliff",
      "1F1B pipeline bubbles & microbatch scaling",
      "Serving-backward lifecycle & T² test-time scaling",
      "Multi-epoch repetition decay",
      "Matrix-preconditioned optimizers (Muon, MARS-M) & W4A16 co-design",
    ],
    implementations: [
      {
        path: "labs/lab03_multi_dimensional_parallelism_and_communication.py",
        role: "64-way FSDP memory sharding, TP interconnect stall ratio, and PP bubble model",
        scope: "Zero-GPU deterministic lab",
      },
      {
        path: "labs/lab04_pretraining_data_scaling_and_matrix_optimizers.py",
        role: "Lifecycle train+serve sizing, repetition decay, and matrix preconditioning model",
        scope: "Zero-GPU deterministic lab",
      },
      {
        path: "labs/lab09_horizon3_hardware_testtime_codesign.py",
        role: "W4A16 quantization roofline paired with compact-model pass@k verification",
        scope: "Zero-GPU deterministic lab",
      },
      {
        path: "labs/lab12_beyond_chinchilla_t2_scaling.py",
        role: "Beyond-Chinchilla T² inference-aware overtraining trade-off model",
        scope: "Zero-GPU deterministic lab",
      },
      {
        path: "labs/lab13_mars_muon_optimizers.py",
        role: "Variance-reduced and matrix-orthogonalized optimizer convergence model",
        scope: "Zero-GPU deterministic lab",
      },
    ],
  },
  "plane-3-rollout-posttraining-studio": {
    deepWhyQuestion: "Why is teaching a model to reason mostly a waiting problem?",
    plainSummary:
      "In synchronous reasoning reinforcement learning, every GPU in a batch waits for the single longest trace before updating weights. At the same time, prompts that almost always fail or always pass produce zero group advantage, wasting rollout compute unless scheduling is asynchronous and routed to mid-difficulty tasks.",
    courseUnit: "Unit 5 · Asynchronous Reasoning Post-Training (RLVR)",
    topics: [
      "Verifiable-reward RL (RLVR) with deterministic code/math graders",
      "Heavy-tailed rollout stragglers & synchronous barrier idle",
      "Length-capped & asynchronous worker refill",
      "GRPO zero-advantage collapse at extreme pass rates",
      "Mid-difficulty curriculum routing (0.2 ≤ p ≤ 0.8)",
      "Off-peak serving GPU leasing & preemption",
    ],
    implementations: [
      {
        path: "services/orchestrator/",
        role: "Off-peak rollout capacity leasing and asynchronous job coordination service",
        scope: "Local service implementation",
      },
      {
        path: "labs/lab05_posttraining_rlvr_and_reasoning_inference.py",
        role: "Sync straggler idle, async length-capped speedup, and GRPO waste model",
        scope: "Zero-GPU deterministic lab",
      },
    ],
  },
  "plane-4-disaggregated-serving-plane": {
    deepWhyQuestion: "Why does one long prompt make everyone else's chat stutter?",
    plainSummary:
      "Reading a long prompt uses heavy parallel math in one burst, while writing reply tokens waits on memory bandwidth. Sharing one GPU lets a long prompt stall active replies, yet splitting prefill and decode only helps when the fabric moves KV caches faster than recomputing them and the host router avoids single-core Python locks.",
    courseUnit: "Unit 6 · Disaggregated Serving & Non-GIL Control",
    topics: [
      "Prefill-decode interference & p99 inter-token latency spikes",
      "400G RDMA vs. 10G Ethernet KV-cache transfer boundary",
      "Auto-collapse to colocated serving on short prompts or slow links",
      "PagedAttention & RadixAttention prefix-cache affinity",
      "Native non-GIL Go data-plane routing & atomic preemption",
      "W3C traceparent propagation, SSE TTFT/TPOT & shadow mirroring",
    ],
    implementations: [
      {
        path: "services/router-go/",
        role: "Non-GIL Go router with radix prefix affinity, interactive preemption, SSE TTFT/TPOT accounting, and non-blocking shadow mirroring",
        scope: "Local service (go test -race verified)",
      },
      {
        path: "labs/lab06_disaggregated_inference_and_kv_serving.py",
        role: "Colocated vs. 400G RDMA vs. 10G Ethernet KV handoff and GIL router starvation model",
        scope: "Zero-GPU deterministic lab",
      },
    ],
  },
  "plane-5-verified-harness-security-os": {
    deepWhyQuestion:
      "Why does a long agent job fail when each step is usually right, and why is refusal alone not enough?",
    plainSummary:
      "Small per-step errors compound exponentially across multi-step runs while raw tool logs bloat working memory. On the security boundary, a single refusal layer is bypassed by encoding, indirect retrieval injection, tool misuse, or fine-tuning on open weights—requiring layered runtime rails, full retry-attributed evaluation, and external audit custody.",
    courseUnit: "Unit 7 & Unit 8 · Agent Harness Verification, Safety & Custody",
    topics: [
      "Multi-step error compounding (p^T) & deterministic test-verified retries",
      "Structured working-state compaction vs. raw log append",
      "Full retry-attributed cost evaluation, Wilson 95% CIs & circuit breakers",
      "4-vector layered runtime guardrails (jailbreak, encoding, RAG, tool allowlists)",
      "Open-weight Tamper-Attack Resistance (TAR) & retain-accuracy tax",
      "Monotonic WORM Object-Lock & KMS custody contract verification",
    ],
    implementations: [
      {
        path: "services/guardrails/",
        role: "Layered runtime input, encoding, indirect-RAG quarantine, and tool-allowlist checks",
        scope: "Local service implementation",
      },
      {
        path: "services/audit_retention/",
        role: "Monotonic create-only checkpoint and WORM/KMS custody contract adapters",
        scope: "Local contract adapter (external durability gate: false)",
      },
      {
        path: "app/backend/shadow_evaluator.py",
        role: "Retry-attributed shadow evaluation with Wilson 95% CIs and reversible circuit breakers",
        scope: "Local backend evaluator",
      },
      {
        path: "labs/lab07_context_engineering_and_harness_design.py",
        role: "Open-loop p^T collapse vs. verified retry harness and context compaction model",
        scope: "Zero-GPU deterministic lab",
      },
      {
        path: "labs/lab08_deployment_guardrails_and_open_weight_safety.py",
        role: "4-vector hosted bypass reduction and open-weight fine-tuning safeguard decay model",
        scope: "Zero-GPU deterministic lab",
      },
    ],
  },
};

function stripInlineMarkdown(text: string): string {
  return text
    .replaceAll("**", "")
    .replace(/(^|\s)\*([^*]+)\*(\s|$)/g, "$1$2$3")
    .replace(/^\*+|\*+$/g, "")
    .trim();
}

const wrapBox: CSSProperties = {
  minWidth: 0,
  overflowWrap: "anywhere",
};

const cardStyle: CSSProperties = {
  ...wrapBox,
  background: "var(--bg-canvas)",
  border: "1px solid var(--border-subtle)",
  borderRadius: "6px",
  padding: "14px 16px",
};

const sandCardStyle: CSSProperties = {
  ...wrapBox,
  background: "var(--bg-sand, var(--tint))",
  border: "1px solid var(--border-subtle)",
  borderRadius: "6px",
  padding: "14px 16px",
};

const eyebrowStyle: CSSProperties = {
  fontFamily: "var(--font-label)",
  fontSize: "12px",
  fontWeight: 700,
  letterSpacing: "0.08em",
  textTransform: "uppercase",
  color: "var(--tone)",
  margin: "0 0 6px",
};

const codePathStyle: CSSProperties = {
  fontSize: "13px",
  overflowWrap: "anywhere",
  wordBreak: "break-word",
  background: "var(--bg-surface)",
  border: "1px solid var(--border-subtle)",
  borderRadius: "4px",
  padding: "2px 6px",
  display: "inline-block",
  maxWidth: "100%",
};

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
  const planeIndex = vision.planes.findIndex((p) => p.id === plane.id);
  const prevPlane = planeIndex > 0 ? vision.planes[planeIndex - 1] : null;
  const nextPlane =
    planeIndex >= 0 && planeIndex < vision.planes.length - 1
      ? vision.planes[planeIndex + 1]
      : null;

  const ids = plane.lab_ids
    .map((l) => l.slice(0, 5))
    .filter((labId) => Boolean(labs[labId]));

  const related = findings.contradictions.filter((c) =>
    ids.some((labId) => c.reality.includes(labId)),
  );

  const planePapers = papers.filter((p) => p.product_plane === plane.id);

  const upstreamContracts = vision.handoffs.filter(
    (e) => e.to_plane === plane.id,
  );
  const downstreamContracts = vision.handoffs.filter(
    (e) => e.from_plane === plane.id,
  );
  const relatedFlywheels = vision.flywheels.filter(
    (f) => f.from_plane === plane.id || f.to_plane === plane.id,
  );

  const atlas = PLANE_ATLAS[plane.id];
  const planeById = new Map(vision.planes.map((p) => [p.id, p]));

  return (
    <>
      <Title
        section={`Product planes / Plane 0${plane.order} of 0${vision.planes.length}`}
        title={plane.name}
      >
        <p>{plane.north_star}</p>
        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            gap: "8px 14px",
            marginTop: "14px",
            alignItems: "center",
            ...wrapBox,
          }}
        >
          <span
            style={{
              ...wrapBox,
              fontFamily: "var(--font-label)",
              fontSize: "12px",
              fontWeight: 700,
              letterSpacing: "0.06em",
              textTransform: "uppercase",
              padding: "4px 10px",
              borderRadius: "999px",
              background: "var(--bg-sand, var(--tint))",
              border: "1px solid var(--border-subtle)",
              color: "var(--ink-primary)",
            }}
          >
            Local / Synthetic Verified · External Production Gate: false
          </span>
          <small style={{ color: "var(--ink-muted)", ...wrapBox }}>
            {plane.fundamental_limits.length}{" "}
            {plane.fundamental_limits.length === 1
              ? "fundamental limit"
              : "fundamental limits"}{" "}
            · {planePapers.length}{" "}
            {planePapers.length === 1 ? "primary paper" : "primary papers"} ·{" "}
            {ids.length} {ids.length === 1 ? "Zero-GPU lab" : "Zero-GPU labs"}
          </small>
        </div>
      </Title>

      {/* Breadth Plane Switcher Bar */}
      <nav
        aria-label="Architecture planes switcher"
        style={{
          display: "grid",
          gridTemplateColumns:
            "repeat(auto-fit, minmax(min(100%, 190px), 1fr))",
          gap: "10px",
          margin: "16px 0 8px",
        }}
      >
        {vision.planes.map((p) => {
          const isCurrent = p.id === plane.id;
          return (
            <a
              key={p.id}
              href={href("/planes/" + p.id)}
              aria-current={isCurrent ? "page" : undefined}
              style={{
                ...wrapBox,
                display: "flex",
                flexDirection: "column",
                justifyContent: "space-between",
                gap: "6px",
                padding: "12px 14px",
                borderRadius: "8px",
                textDecoration: "none",
                background: isCurrent
                  ? "var(--bg-sand, var(--tint))"
                  : "var(--bg-surface)",
                border: isCurrent
                  ? "2px solid var(--accent-rust)"
                  : "1px solid var(--border-subtle)",
                color: "var(--ink-primary)",
              }}
            >
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  gap: "8px",
                  flexWrap: "wrap",
                }}
              >
                <span
                  style={{
                    fontFamily: "var(--font-label)",
                    fontSize: "12px",
                    fontWeight: 700,
                    letterSpacing: "0.08em",
                    textTransform: "uppercase",
                    color: isCurrent ? "var(--accent-rust)" : "var(--tone)",
                  }}
                >
                  Plane 0{p.order}
                </span>
                <span
                  style={{
                    fontFamily: "var(--font-label)",
                    fontSize: "11px",
                    fontWeight: 600,
                    padding: "1px 8px",
                    borderRadius: "999px",
                    border: "1px solid var(--border-subtle)",
                    background: "var(--bg-canvas)",
                    color: "var(--ink-muted)",
                  }}
                >
                  {p.fundamental_limits.length}{" "}
                  {p.fundamental_limits.length === 1 ? "limit" : "limits"}
                </span>
              </div>
              <strong
                style={{
                  fontSize: "14px",
                  lineHeight: 1.3,
                  color: "var(--ink-primary)",
                  ...wrapBox,
                }}
              >
                {p.name}
              </strong>
            </a>
          );
        })}
      </nav>

      {/* 01 · The Physical Wall & Deep "Why" Research Problem */}
      <section aria-labelledby="plane-sec-01">
        <p style={eyebrowStyle}>
          {atlas?.courseUnit ?? "First-Principles Physical Wall"}
        </p>
        <h2 id="plane-sec-01">
          01 · The physical wall &amp; deep &ldquo;Why&rdquo; research problem
        </h2>

        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            gap: "6px",
            marginBottom: "16px",
          }}
        >
          {plane.fundamental_limits.map((s) => (
            <LimitBadge key={s} name={s} />
          ))}
        </div>

        {atlas && (
          <div
            style={{
              ...sandCardStyle,
              borderLeft: "4px solid var(--tone)",
              marginBottom: "18px",
            }}
          >
            <p style={eyebrowStyle}>Deep &ldquo;Why&rdquo; Question</p>
            <h3 style={{ margin: "0 0 8px", fontSize: "19px" }}>
              {atlas.deepWhyQuestion}
            </h3>
            <p style={{ margin: 0, color: "var(--ink-primary)" }}>
              {atlas.plainSummary}
            </p>
          </div>
        )}

        <h3 style={{ margin: "18px 0 10px" }}>
          Verified Zero-GPU lab takeaways
        </h3>
        <div
          style={{
            display: "grid",
            gridTemplateColumns:
              "repeat(auto-fit, minmax(min(100%, 280px), 1fr))",
            gap: "12px",
            marginBottom: "18px",
          }}
        >
          {ids.map((labId) => {
            const lab = labs[labId];
            return (
              <article
                key={labId}
                style={{
                  ...cardStyle,
                  marginTop: 0,
                  display: "flex",
                  flexDirection: "column",
                  gap: "8px",
                }}
              >
                <div
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    gap: "8px",
                    flexWrap: "wrap",
                  }}
                >
                  <code style={codePathStyle}>{labId}</code>
                  <LimitBadge name={lab.report.fundamental_limit} />
                </div>
                <strong style={{ fontSize: "15px", lineHeight: 1.35 }}>
                  {lab.report.topic}
                </strong>
                <p style={{ margin: 0, color: "var(--ink-muted)", fontSize: "15px" }}>
                  {lab.report.takeaway}
                </p>
              </article>
            );
          })}
        </div>

        {atlas && (
          <div>
            <h3 style={{ margin: "18px 0 10px" }}>
              Core topics &amp; subtopics in this plane
            </h3>
            <div
              style={{
                display: "flex",
                flexWrap: "wrap",
                gap: "8px",
              }}
            >
              {atlas.topics.map((topic) => (
                <span
                  key={topic}
                  style={{
                    ...wrapBox,
                    fontSize: "13px",
                    lineHeight: 1.35,
                    padding: "6px 11px",
                    borderRadius: "6px",
                    background: "var(--bg-canvas)",
                    border: "1px solid var(--border-subtle)",
                    color: "var(--ink-primary)",
                  }}
                >
                  {topic}
                </span>
              ))}
            </div>
          </div>
        )}
      </section>

      {/* 02 · Why Naive Shortcuts Fail (Contradictions & Gaps) */}
      <section aria-labelledby="plane-sec-02">
        <p style={eyebrowStyle}>Three-Lens Gap Diagnosis</p>
        <h2 id="plane-sec-02">
          02 · Why naive shortcuts fail (contradictions &amp; gaps)
        </h2>
        <p style={{ color: "var(--ink-muted)", marginTop: 0 }}>
          Open each card to compare common shortcut claims against fixed-input
          lab measurements and the engineering rule that resolves the gap.
        </p>
        {related.length === 0 ? (
          <p style={{ color: "var(--ink-muted)" }}>
            No plane-specific contradiction entries matched this plane&apos;s
            lab IDs.
          </p>
        ) : (
          <div style={{ display: "grid", gap: "12px" }}>
            {related.map((c, idx) => (
              <details
                key={c.title}
                open={idx === 0}
                style={{
                  ...cardStyle,
                  padding: "14px 16px",
                }}
              >
                <summary
                  style={{
                    ...wrapBox,
                    fontSize: "16px",
                    lineHeight: 1.4,
                    color: "var(--ink-primary)",
                  }}
                >
                  {c.title}
                </summary>
                <div
                  style={{
                    display: "grid",
                    gridTemplateColumns:
                      "repeat(auto-fit, minmax(min(100%, 230px), 1fr))",
                    gap: "12px",
                    marginTop: "14px",
                  }}
                >
                  <div
                    style={{
                      ...wrapBox,
                      padding: "12px",
                      borderRadius: "6px",
                      background: "var(--bg-surface)",
                      border: "1px solid var(--border-subtle)",
                    }}
                  >
                    <p style={eyebrowStyle}>Naive shortcut / hype</p>
                    <p
                      style={{
                        margin: 0,
                        fontStyle: "italic",
                        color: "var(--ink-muted)",
                      }}
                    >
                      {stripInlineMarkdown(c.hype)}
                    </p>
                  </div>
                  <div
                    style={{
                      ...wrapBox,
                      padding: "12px",
                      borderRadius: "6px",
                      background: "var(--bg-surface)",
                      border: "1px solid var(--border-subtle)",
                    }}
                  >
                    <p style={eyebrowStyle}>Measured reality</p>
                    <p style={{ margin: 0, whiteSpace: "pre-line" }}>
                      {stripInlineMarkdown(c.reality)}
                    </p>
                  </div>
                  <div
                    style={{
                      ...sandCardStyle,
                      borderLeft: "3px solid var(--accent-rust)",
                    }}
                  >
                    <p
                      style={{
                        ...eyebrowStyle,
                        color: "var(--accent-rust)",
                      }}
                    >
                      Engineering rule
                    </p>
                    <p style={{ margin: 0, fontWeight: 500 }}>
                      {stripInlineMarkdown(c.rule)}
                    </p>
                  </div>
                </div>
              </details>
            ))}
          </div>
        )}
      </section>

      {/* 03 · SOTA Mechanism, Live Services & Upstream/Downstream Contracts */}
      <section aria-labelledby="plane-sec-03">
        <p style={eyebrowStyle}>Architecture &amp; System Contracts</p>
        <h2 id="plane-sec-03">
          03 · SOTA mechanism, live services &amp; upstream/downstream contracts
        </h2>

        <h3 style={{ margin: "12px 0 10px" }}>Mechanism stack</h3>
        <div
          style={{
            display: "grid",
            gridTemplateColumns:
              "repeat(auto-fit, minmax(min(100%, 250px), 1fr))",
            gap: "12px",
            marginBottom: "22px",
          }}
        >
          {plane.sota_stack.map((item, idx) => (
            <div key={item} style={cardStyle}>
              <p style={eyebrowStyle}>Mechanism 0{idx + 1}</p>
              <p style={{ margin: 0 }}>{item}</p>
            </div>
          ))}
        </div>

        {atlas && (
          <div style={{ marginBottom: "24px" }}>
            <div
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                flexWrap: "wrap",
                gap: "8px",
                marginBottom: "10px",
              }}
            >
              <h3 style={{ margin: 0 }}>
                Repository implementation map &amp; services
              </h3>
              <span
                style={{
                  ...wrapBox,
                  fontFamily: "var(--font-label)",
                  fontSize: "11px",
                  fontWeight: 700,
                  letterSpacing: "0.06em",
                  textTransform: "uppercase",
                  padding: "3px 9px",
                  borderRadius: "999px",
                  background: "var(--bg-sand, var(--tint))",
                  border: "1px solid var(--border-subtle)",
                  color: "var(--ink-muted)",
                }}
              >
                Local / Synthetic Verified · External Production Gate: false
              </span>
            </div>
            <div
              style={{
                display: "grid",
                gridTemplateColumns:
                  "repeat(auto-fit, minmax(min(100%, 260px), 1fr))",
                gap: "12px",
              }}
            >
              {atlas.implementations.map((impl) => (
                <div key={impl.path} style={cardStyle}>
                  <code style={codePathStyle}>{impl.path}</code>
                  <p style={{ margin: "8px 0 6px", fontSize: "14px" }}>
                    {impl.role}
                  </p>
                  <small style={{ color: "var(--ink-muted)" }}>
                    {impl.scope}
                  </small>
                </div>
              ))}
            </div>
          </div>
        )}

        <h3 style={{ margin: "18px 0 10px" }}>
          Upstream → Current → Downstream handoff contracts
        </h3>
        <div
          style={{
            display: "grid",
            gridTemplateColumns:
              "repeat(auto-fit, minmax(min(100%, 240px), 1fr))",
            gap: "12px",
          }}
        >
          {/* Upstream column */}
          <div style={cardStyle}>
            <p style={eyebrowStyle}>
              Upstream inputs ({upstreamContracts.length})
            </p>
            {upstreamContracts.length === 0 ? (
              <p style={{ margin: 0, color: "var(--ink-muted)", fontSize: "14px" }}>
                No upstream plane handoffs feed this plane directly.
              </p>
            ) : (
              <div style={{ display: "grid", gap: "10px" }}>
                {upstreamContracts.map((e) => {
                  const source = planeById.get(e.from_plane);
                  return (
                    <div
                      className="contract"
                      key={e.from_plane + "->" + e.to_plane}
                      style={{
                        ...wrapBox,
                        paddingTop: "4px",
                        paddingBottom: "4px",
                      }}
                    >
                      <div>
                        <a href={href("/planes/" + e.from_plane)}>
                          Plane 0{source?.order}: {source?.name ?? e.from_plane}
                        </a>{" "}
                        → <strong>Current</strong>
                      </div>
                      <p
                        style={{
                          margin: "4px 0 0",
                          fontSize: "14px",
                          color: "var(--ink-muted)",
                        }}
                      >
                        {e.mechanism}
                      </p>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Current plane anchor */}
          <div
            style={{
              ...sandCardStyle,
              border: "2px solid var(--accent-rust)",
              display: "flex",
              flexDirection: "column",
              justifyContent: "center",
              gap: "8px",
            }}
          >
            <p style={{ ...eyebrowStyle, color: "var(--accent-rust)" }}>
              Current plane · Plane 0{plane.order}
            </p>
            <strong style={{ fontSize: "17px", lineHeight: 1.3 }}>
              {plane.name}
            </strong>
            <p style={{ margin: 0, fontSize: "14px", color: "var(--ink-muted)" }}>
              {plane.north_star}
            </p>
          </div>

          {/* Downstream column */}
          <div style={cardStyle}>
            <p style={eyebrowStyle}>
              Downstream outputs ({downstreamContracts.length})
            </p>
            {downstreamContracts.length === 0 ? (
              <p style={{ margin: 0, color: "var(--ink-muted)", fontSize: "14px" }}>
                No downstream plane handoffs leave this plane directly.
              </p>
            ) : (
              <div style={{ display: "grid", gap: "10px" }}>
                {downstreamContracts.map((e) => {
                  const target = planeById.get(e.to_plane);
                  return (
                    <div
                      className="contract"
                      key={e.from_plane + "->" + e.to_plane}
                      style={{
                        ...wrapBox,
                        paddingTop: "4px",
                        paddingBottom: "4px",
                      }}
                    >
                      <div>
                        <strong>Current</strong> →{" "}
                        <a href={href("/planes/" + e.to_plane)}>
                          Plane 0{target?.order}: {target?.name ?? e.to_plane}
                        </a>
                      </div>
                      <p
                        style={{
                          margin: "4px 0 0",
                          fontSize: "14px",
                          color: "var(--ink-muted)",
                        }}
                      >
                        {e.mechanism}
                      </p>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>

        {relatedFlywheels.length > 0 && (
          <div style={{ marginTop: "18px" }}>
            <h3 style={{ margin: "0 0 10px" }}>Cross-plane feedback flywheels</h3>
            <div
              style={{
                display: "grid",
                gridTemplateColumns:
                  "repeat(auto-fit, minmax(min(100%, 260px), 1fr))",
                gap: "12px",
              }}
            >
              {relatedFlywheels.map((fw) => {
                const fromPlane = planeById.get(fw.from_plane);
                const toPlane = planeById.get(fw.to_plane);
                return (
                  <div key={fw.id} style={cardStyle}>
                    <p style={eyebrowStyle}>{fw.name}</p>
                    <p style={{ margin: "0 0 8px", fontSize: "14px" }}>
                      {fw.mechanism}
                    </p>
                    <small style={{ color: "var(--ink-muted)" }}>
                      <a href={href("/planes/" + fw.from_plane)}>
                        Plane 0{fromPlane?.order}
                      </a>{" "}
                      →{" "}
                      <a href={href("/planes/" + fw.to_plane)}>
                        Plane 0{toPlane?.order}
                      </a>
                    </small>
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </section>

      {/* 04 · North-Star KPIs, Disproof / Kill Criteria & Linked Evidence */}
      <section aria-labelledby="plane-sec-04">
        <p style={eyebrowStyle}>Verification Targets &amp; Reversal Gate</p>
        <h2 id="plane-sec-04">
          04 · North-star KPIs, disproof / kill criteria &amp; linked evidence
        </h2>

        <h3 style={{ margin: "12px 0 10px" }}>North-star KPI targets</h3>
        <div
          style={{
            display: "grid",
            gridTemplateColumns:
              "repeat(auto-fit, minmax(min(100%, 220px), 1fr))",
            gap: "12px",
            marginBottom: "20px",
          }}
        >
          {plane.kpis.map((k, idx) => (
            <div key={k} style={cardStyle}>
              <p style={eyebrowStyle}>Target 0{idx + 1}</p>
              <strong style={{ fontSize: "15px", lineHeight: 1.4 }}>{k}</strong>
            </div>
          ))}
        </div>

        <div
          style={{
            ...sandCardStyle,
            borderLeft: "4px solid var(--accent-rust)",
            marginBottom: "24px",
          }}
        >
          <p style={{ ...eyebrowStyle, color: "var(--accent-rust)" }}>
            Disproof / Reversal Boundary
          </p>
          <h3 style={{ margin: "0 0 6px" }}>Kill criterion</h3>
          <p style={{ margin: 0 }}>{plane.kill_criterion}</p>
        </div>

        <h3 style={{ margin: "18px 0 10px" }}>
          Linked primary papers ({planePapers.length})
        </h3>
        <div
          style={{
            display: "grid",
            gridTemplateColumns:
              "repeat(auto-fit, minmax(min(100%, 280px), 1fr))",
            gap: "12px",
            marginBottom: "24px",
          }}
        >
          {planePapers.map((p) => (
            <article
              key={p.id}
              style={{
                ...cardStyle,
                marginTop: 0,
                display: "flex",
                flexDirection: "column",
                gap: "8px",
              }}
            >
              <div
                style={{
                  display: "flex",
                  flexWrap: "wrap",
                  gap: "6px",
                  alignItems: "center",
                  justifyContent: "space-between",
                }}
              >
                <small style={{ color: "var(--ink-muted)", fontWeight: 600 }}>
                  {p.venue} · {p.year}
                </small>
                <span
                  style={{
                    fontFamily: "var(--font-label)",
                    fontSize: "11px",
                    fontWeight: 700,
                    textTransform: "uppercase",
                    letterSpacing: "0.06em",
                    padding: "2px 8px",
                    borderRadius: "999px",
                    background: "var(--bg-sand, var(--tint))",
                    border: "1px solid var(--border-subtle)",
                  }}
                >
                  {label(p.lens)}
                </span>
              </div>
              <a
                href={p.url}
                style={{
                  fontWeight: 600,
                  fontSize: "16px",
                  lineHeight: 1.35,
                  ...wrapBox,
                }}
              >
                {p.title}
              </a>
              <div>
                <LimitBadge name={p.fundamental_limit} />
              </div>
              <p style={{ margin: 0, fontSize: "14px" }}>
                <strong>Verified delta:</strong> {p.verified_delta}
              </p>
              <p
                style={{
                  margin: 0,
                  fontSize: "13px",
                  color: "var(--ink-muted)",
                }}
              >
                <strong>Breakpoint:</strong> {p.breakpoint_condition}
              </p>
              <small style={{ color: "var(--ink-muted)", ...wrapBox }}>
                Pinned source: <code style={codePathStyle}>{p.pinned_local_source}</code>{" "}
                · sha256 <code>{p.source_sha256.slice(0, 12)}</code>
              </small>
            </article>
          ))}
        </div>

        <h3 style={{ margin: "18px 0 10px" }}>
          Linked Zero-GPU verification labs ({ids.length})
        </h3>
        <div
          style={{
            display: "grid",
            gridTemplateColumns:
              "repeat(auto-fit, minmax(min(100%, 260px), 1fr))",
            gap: "12px",
          }}
        >
          {ids.map((labId) => {
            const lab = labs[labId];
            return (
              <div
                key={labId}
                style={{
                  ...cardStyle,
                  display: "flex",
                  flexDirection: "column",
                  justifyContent: "space-between",
                  gap: "10px",
                }}
              >
                <div style={{ display: "grid", gap: "6px", ...wrapBox }}>
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      flexWrap: "wrap",
                      gap: "6px",
                    }}
                  >
                    <code style={codePathStyle}>{labId}</code>
                    <LimitBadge name={lab.report.fundamental_limit} />
                  </div>
                  <a
                    href={href("/lab?id=" + labId)}
                    style={{ fontWeight: 600, fontSize: "15px", lineHeight: 1.35 }}
                  >
                    {labId} · {lab.report.topic}
                  </a>
                  <p
                    style={{
                      margin: 0,
                      fontSize: "14px",
                      color: "var(--ink-muted)",
                    }}
                  >
                    {lab.report.takeaway}
                  </p>
                </div>
                <div>
                  <a
                    href={href("/lab?id=" + labId)}
                    style={{
                      fontFamily: "var(--font-label)",
                      fontWeight: 700,
                      fontSize: "13px",
                      letterSpacing: "0.04em",
                      textTransform: "uppercase",
                    }}
                  >
                    Open interactive lab →
                  </a>
                </div>
              </div>
            );
          })}
        </div>

        {/* Adjacent plane navigation footer */}
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            flexWrap: "wrap",
            gap: "12px",
            marginTop: "24px",
            paddingTop: "16px",
            borderTop: "1px solid var(--border-subtle)",
          }}
        >
          {prevPlane ? (
            <a href={href("/planes/" + prevPlane.id)} style={wrapBox}>
              ← Plane 0{prevPlane.order}: {prevPlane.name}
            </a>
          ) : (
            <span />
          )}
          {nextPlane ? (
            <a href={href("/planes/" + nextPlane.id)} style={wrapBox}>
              Plane 0{nextPlane.order}: {nextPlane.name} →
            </a>
          ) : (
            <span />
          )}
        </div>
      </section>

      {plane.id === "plane-3-rollout-posttraining-studio" && <RlvrScheduler />}
      {plane.id === "plane-5-verified-harness-security-os" && (
        <HarnessCompaction />
      )}
    </>
  );
}
