import { useEffect, useMemo, useRef, useState } from "react";
import { base, href } from "../api/client";

type PaletteGroup =
  | "Routes"
  | "Publishing"
  | "Product Planes"
  | "Interactive Labs"
  | "Actions";

type PaletteItem = {
  id: string;
  group: PaletteGroup;
  label: string;
  detail: string;
  badge: string;
  keywords: string;
  target?: string;
  scrollTarget?: string;
  directPath?: string;
  action?: "toggle-theme";
};

const GROUP_ORDER: PaletteGroup[] = [
  "Routes",
  "Publishing",
  "Product Planes",
  "Interactive Labs",
  "Actions",
];

const STATIC_ITEMS: PaletteItem[] = [
  // Routes
  {
    id: "route-home",
    group: "Routes",
    label: "Coding-agent decisions",
    detail: "Evidence-backed coding-agent decision workbench and flywheel overview",
    badge: "/",
    keywords: "home overview coding agent decisions flywheel",
    target: "/",
  },
  {
    id: "route-diagnostics",
    group: "Routes",
    label: "Platform Diagnostics & Publishing Hub",
    detail: "Storage readiness, W3C traceparent middleware, Plane 1–5 deploy artifacts, and governance gates",
    badge: "#diagnostics",
    keywords: "platform diagnostics storage postgres rls sqlite traceparent middleware publishing hub overview governance gates",
    target: "/?section=section-diagnostics",
    scrollTarget: "section-diagnostics",
  },
  {
    id: "route-decisions",
    group: "Routes",
    label: "Decision review",
    detail: "Saved tenant decision records, review packets, and outcome follow-up",
    badge: "/decisions",
    keywords: "decision review tenant records preregistration outcomes",
    target: "/decisions",
  },
  {
    id: "route-papers",
    group: "Routes",
    label: "Papers & findings",
    detail: "Primary-source paper atlas and verified empirical findings",
    badge: "/papers",
    keywords: "papers findings atlas research literature",
    target: "/papers",
  },
  {
    id: "route-lab",
    group: "Routes",
    label: "Tradeoff lab",
    detail: "Interactive zero-GPU mechanism simulations across labs 01–09",
    badge: "/lab",
    keywords: "tradeoff lab simulations interactive sliders breakpoints",
    target: "/lab",
  },
  {
    id: "route-planes",
    group: "Routes",
    label: "Product planes",
    detail: "Five-plane AetherStack architecture and handoff contracts",
    badge: "/planes",
    keywords: "product planes architecture handoffs",
    target: "/planes",
  },
  {
    id: "route-learn",
    group: "Routes",
    label: "MML & podcasts",
    detail: "Plain-language 5-rung Why-Ladder briefs and NotebookLM audio kits",
    badge: "/learn",
    keywords: "learn mml podcasts why ladder notebooklm study",
    target: "/learn",
  },

  // Publishing
  {
    id: "publishing-whitepaper",
    group: "Publishing",
    label: "First-Principles 5-Whys Whitepaper",
    detail: "SHA-256 pinned long-form synthesis tracing system limits from silicon to agent harnesses",
    badge: "/publishing/whitepaper",
    keywords: "whitepaper 5 whys first principles publishing document html",
    directPath: "/publishing/whitepaper",
  },
  {
    id: "publishing-slides",
    group: "Publishing",
    label: "16-Slide Conference Keynote Deck",
    detail: "SHA-256 pinned conference and course keynote deck with custom 2.5D illustrations",
    badge: "/publishing/slides",
    keywords: "slides keynote deck 16 slide conference presentation publishing",
    directPath: "/publishing/slides",
  },

  // 5 Product Planes
  {
    id: "plane-1",
    group: "Product Planes",
    label: "Plane 1 · Silicon-Aware Runtime",
    detail: "Silicon-Aware Kernel & Model Runtime — Roofline, FlashAttention, SonicMoE",
    badge: "Plane 1",
    keywords: "plane 1 silicon aware kernel model runtime roofline flashattention sonicmoe kv",
    target: "/planes/plane-1-silicon-aware-runtime",
  },
  {
    id: "plane-2",
    group: "Product Planes",
    label: "Plane 2 · Lifecycle Training Fabric",
    detail: "Lifecycle-Optimal Training Fabric — 5D parallelism, memory-bounded architecture, T2 sizing",
    badge: "Plane 2",
    keywords: "plane 2 lifecycle optimal training fabric memory bounded architecture fsdp 5d parallelism chinchilla",
    target: "/planes/plane-2-lifecycle-training-fabric",
  },
  {
    id: "plane-3",
    group: "Product Planes",
    label: "Plane 3 · Rollout & Post-Training Studio",
    detail: "Rollout-Native Post-Training & Verifier Studio — async RLVR & GRPO curriculum",
    badge: "Plane 3",
    keywords: "plane 3 rollout post training verifier studio rlvr grpo straggler",
    target: "/planes/plane-3-rollout-posttraining-studio",
  },
  {
    id: "plane-4",
    group: "Product Planes",
    label: "Plane 4 · Disaggregated Serving",
    detail: "Disaggregated SLO Serving Plane — prefill-decode RDMA & non-GIL routing",
    badge: "Plane 4",
    keywords: "plane 4 disaggregated slo serving plane prefill decode rdma kv dynamo router",
    target: "/planes/plane-4-disaggregated-serving-plane",
  },
  {
    id: "plane-5",
    group: "Product Planes",
    label: "Plane 5 · Verified Harness & Security OS",
    detail: "Verified Agent Harness & Continuous Security OS — compaction, guardrails, TAR",
    badge: "Plane 5",
    keywords: "plane 5 verified agent harness continuous security os compaction guardrails garak tar",
    target: "/planes/plane-5-verified-harness-security-os",
  },

  // Interactive Labs (lab01..lab09)
  {
    id: "lab-01",
    group: "Interactive Labs",
    label: "lab01 · Roofline & FlashAttention",
    detail: "Roofline ceilings, SRAM tiling & SonicMoE token rounding",
    badge: "lab01",
    keywords: "lab01 lab 01 roofline flashattention tiling sonicmoe h100 sram hbm",
    target: "/lab?id=lab01",
  },
  {
    id: "lab-02",
    group: "Interactive Labs",
    label: "lab02 · MoE & Latent KV Compression",
    detail: "MoE capacity-compute decoupling & MHA vs GQA vs MLA vs Hybrid KV",
    badge: "lab02",
    keywords: "lab02 lab 02 moe latent kv cache compression mha gqa mla hybrid sparse long context",
    target: "/lab?id=lab02",
  },
  {
    id: "lab-03",
    group: "Interactive Labs",
    label: "lab03 · 5D Parallelism & Communication",
    detail: "FSDP sharding, NVLink vs InfiniBand cliffs & pipeline bubbles",
    badge: "lab03",
    keywords: "lab03 lab 03 5d parallelism fsdp nvlink infiniband pipeline bubble communication",
    target: "/lab?id=lab03",
  },
  {
    id: "lab-04",
    group: "Interactive Labs",
    label: "lab04 · Pretraining Scaling & Optimizers",
    detail: "Inference-aware overtraining, repetition decay & matrix optimizers",
    badge: "lab04",
    keywords: "lab04 lab 04 pretraining data scaling chinchilla overtraining muon matrix optimizers",
    target: "/lab?id=lab04",
  },
  {
    id: "lab-05",
    group: "Interactive Labs",
    label: "lab05 · RLVR Rollout Stragglers & GRPO",
    detail: "Heavy-tailed reasoning rollouts & GRPO zero-advantage batch waste",
    badge: "lab05",
    keywords: "lab05 lab 05 posttraining rlvr reasoning rollout straggler grpo zero advantage",
    target: "/lab?id=lab05",
  },
  {
    id: "lab-06",
    group: "Interactive Labs",
    label: "lab06 · Disaggregated Prefill-Decode",
    detail: "RDMA KV transfer, p99 ITL & host-CPU GIL router starvation",
    badge: "lab06",
    keywords: "lab06 lab 06 disaggregated inference prefill decode rdma kv serving gil router itl",
    target: "/lab?id=lab06",
  },
  {
    id: "lab-07",
    group: "Interactive Labs",
    label: "lab07 · Verified Harness & Compaction",
    detail: "Open-loop error compounding vs step-verified harness & state compaction",
    badge: "lab07",
    keywords: "lab07 lab 07 context engineering compaction verified harness retry error compounding",
    target: "/lab?id=lab07",
  },
  {
    id: "lab-08",
    group: "Interactive Labs",
    label: "lab08 · Guardrails & Open-Weight Safety",
    detail: "Layered runtime guardrails vs open-weight fine-tuning safeguard decay",
    badge: "lab08",
    keywords: "lab08 lab 08 deployment guardrails sandbox open weight safety tar refusal bypass",
    target: "/lab?id=lab08",
  },
  {
    id: "lab-09",
    group: "Interactive Labs",
    label: "lab09 · Horizon-3 Hardware & Test-Time Co-Design",
    detail: "W4A16/FP4 accelerator roofline × T2 test-time scaling co-design",
    badge: "lab09",
    keywords: "lab09 lab 09 horizon 3 hardware test time co design w4a16 fp4 t2 verifier",
    target: "/lab?id=lab09",
  },
];

export function CommandPalette({
  open,
  onClose,
  onToggle,
  dark,
  onToggleTheme,
}: {
  open: boolean;
  onClose: () => void;
  onToggle: () => void;
  dark: boolean;
  onToggleTheme: () => void;
}) {
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const optionRefs = useRef<Array<HTMLButtonElement | null>>([]);

  const allItems = useMemo<PaletteItem[]>(
    () => [
      ...STATIC_ITEMS,
      {
        id: "action-toggle-theme",
        group: "Actions",
        label: dark ? "Switch to Light theme" : "Switch to Dark theme",
        detail: "Toggle Light/Dark color theme across the workbench",
        badge: dark ? "Light" : "Dark",
        keywords: "toggle light dark theme color mode appearance",
        action: "toggle-theme",
      },
    ],
    [dark],
  );

  const filtered = useMemo(() => {
    const terms = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
    if (terms.length === 0) return allItems;
    return allItems.filter((item) => {
      const haystack =
        `${item.group} ${item.label} ${item.detail} ${item.badge} ${item.keywords} ${item.target ?? ""} ${item.directPath ?? ""}`.toLowerCase();
      return terms.every((term) => haystack.includes(term));
    });
  }, [allItems, query]);

  const grouped = useMemo(() => {
    const sections: Array<{
      group: PaletteGroup;
      items: Array<{ item: PaletteItem; flatIndex: number }>;
    }> = [];
    let flatIndex = 0;
    for (const group of GROUP_ORDER) {
      const groupItems = filtered.filter((item) => item.group === group);
      if (groupItems.length > 0) {
        sections.push({
          group,
          items: groupItems.map((item) => ({ item, flatIndex: flatIndex++ })),
        });
      }
    }
    return sections;
  }, [filtered]);

  const flatItems = useMemo(
    () => grouped.flatMap((section) => section.items.map((entry) => entry.item)),
    [grouped],
  );

  useEffect(() => {
    const onGlobalKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        onToggle();
        return;
      }
      if (e.key === "Escape" && open) {
        e.preventDefault();
        onClose();
      }
    };
    window.addEventListener("keydown", onGlobalKeyDown);
    return () => window.removeEventListener("keydown", onGlobalKeyDown);
  }, [open, onClose, onToggle]);

  useEffect(() => {
    if (!open) return;
    setQuery("");
    setActiveIndex(0);
    const frame = window.requestAnimationFrame(() => {
      inputRef.current?.focus();
    });
    return () => window.cancelAnimationFrame(frame);
  }, [open]);

  useEffect(() => {
    setActiveIndex(0);
  }, [query]);

  useEffect(() => {
    if (!open) return;
    const activeEl = optionRefs.current[activeIndex];
    if (activeEl && typeof activeEl.scrollIntoView === "function") {
      activeEl.scrollIntoView({ block: "nearest" });
    }
  }, [activeIndex, open, flatItems.length]);

  const selectItem = (item: PaletteItem) => {
    if (item.action === "toggle-theme") {
      onToggleTheme();
      onClose();
      return;
    }
    if (item.scrollTarget) {
      onClose();
      const targetEl = document.getElementById(item.scrollTarget);
      if (targetEl) {
        targetEl.scrollIntoView({ behavior: "smooth", block: "start" });
        return;
      }
    }
    if (item.directPath) {
      onClose();
      window.location.assign(base + item.directPath.replace(/^\/+/, ""));
      return;
    }
    if (item.target) {
      onClose();
      window.location.assign(href(item.target));
    }
  };

  if (!open) return null;

  const activeItem = flatItems[activeIndex];

  return (
    <div
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      style={{
        position: "fixed",
        inset: 0,
        zIndex: 100,
        display: "flex",
        alignItems: "flex-start",
        justifyContent: "center",
        padding: "min(12vh, 88px) 12px 12px",
        background: "rgba(24, 19, 16, 0.52)",
        backdropFilter: "blur(2px)",
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Quick jump command palette"
        style={{
          width: "100%",
          maxWidth: "min(560px, calc(100vw - 24px))",
          maxHeight: "min(75vh, 520px)",
          display: "flex",
          flexDirection: "column",
          background: "var(--bg-surface)",
          color: "var(--ink-primary)",
          border: "1.5px solid var(--border-subtle)",
          borderRadius: "10px",
          boxShadow: "0 20px 48px rgba(0, 0, 0, 0.28)",
          overflow: "hidden",
        }}
      >
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: "8px",
            padding: "12px",
            borderBottom: "1px solid var(--border-subtle)",
            background: "var(--bg-canvas)",
          }}
        >
          <input
            ref={inputRef}
            type="text"
            role="combobox"
            aria-expanded={true}
            aria-controls="command-palette-listbox"
            aria-activedescendant={
              activeItem ? `command-palette-option-${activeItem.id}` : undefined
            }
            aria-label="Search routes, product planes, labs, and actions"
            placeholder="Jump to route, plane, lab, or action…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") {
                e.preventDefault();
                if (flatItems.length > 0) {
                  setActiveIndex((prev) => (prev + 1) % flatItems.length);
                }
              } else if (e.key === "ArrowUp") {
                e.preventDefault();
                if (flatItems.length > 0) {
                  setActiveIndex(
                    (prev) => (prev - 1 + flatItems.length) % flatItems.length,
                  );
                }
              } else if (e.key === "Enter") {
                e.preventDefault();
                if (activeItem) selectItem(activeItem);
              } else if (e.key === "Escape") {
                e.preventDefault();
                onClose();
              }
            }}
            style={{
              flex: 1,
              minWidth: 0,
              background: "var(--bg-surface)",
              color: "var(--ink-primary)",
              border: "1px solid var(--border-subtle)",
              borderRadius: "6px",
              padding: "9px 12px",
              fontFamily: "var(--font-body)",
              fontSize: "15px",
              outlineColor: "var(--focus)",
            }}
          />
          <button
            type="button"
            aria-label="Close quick jump palette"
            onClick={onClose}
            style={{
              flexShrink: 0,
              padding: "7px 10px",
              fontSize: "12px",
              background: "var(--bg-surface)",
              color: "var(--ink-muted)",
              border: "1px solid var(--border-subtle)",
              borderRadius: "6px",
            }}
          >
            Esc
          </button>
        </div>

        <div
          id="command-palette-listbox"
          role="listbox"
          aria-label="Quick jump destinations"
          style={{
            flex: 1,
            overflowY: "auto",
            overflowX: "hidden",
            padding: "8px",
          }}
        >
          {grouped.length === 0 ? (
            <div
              style={{
                padding: "24px 12px",
                textAlign: "center",
                color: "var(--ink-muted)",
                fontSize: "14px",
              }}
            >
              No matching destinations for &ldquo;{query.trim()}&rdquo;.
            </div>
          ) : (
            grouped.map((section) => (
              <div key={section.group} style={{ marginBottom: "8px" }}>
                <div
                  style={{
                    padding: "6px 10px 4px",
                    fontFamily: "var(--font-label)",
                    fontSize: "11px",
                    fontWeight: 700,
                    letterSpacing: "0.08em",
                    textTransform: "uppercase",
                    color: "var(--ink-muted)",
                  }}
                >
                  {section.group}
                </div>
                {section.items.map(({ item, flatIndex }) => {
                  const isActive = flatIndex === activeIndex;
                  return (
                    <button
                      key={item.id}
                      id={`command-palette-option-${item.id}`}
                      ref={(el) => {
                        optionRefs.current[flatIndex] = el;
                      }}
                      type="button"
                      role="option"
                      aria-selected={isActive}
                      onMouseEnter={() => setActiveIndex(flatIndex)}
                      onClick={() => selectItem(item)}
                      style={{
                        width: "100%",
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "space-between",
                        gap: "10px",
                        textAlign: "left",
                        padding: "9px 10px",
                        marginBottom: "2px",
                        borderRadius: "6px",
                        border: isActive
                          ? "1px solid var(--accent-rust)"
                          : "1px solid transparent",
                        background: isActive
                          ? "var(--bg-sand, var(--sand))"
                          : "transparent",
                        color: "var(--ink-primary)",
                        fontFamily: "var(--font-body)",
                        fontWeight: 400,
                        minWidth: 0,
                      }}
                    >
                      <span
                        style={{
                          display: "flex",
                          flexDirection: "column",
                          minWidth: 0,
                          flex: 1,
                        }}
                      >
                        <span
                          style={{
                            fontFamily: "var(--font-label)",
                            fontWeight: 600,
                            fontSize: "14px",
                            color: "var(--ink-primary)",
                            overflowWrap: "anywhere",
                          }}
                        >
                          {item.label}
                        </span>
                        <span
                          style={{
                            fontSize: "12px",
                            color: "var(--ink-muted)",
                            lineHeight: 1.35,
                            overflowWrap: "anywhere",
                          }}
                        >
                          {item.detail}
                        </span>
                      </span>
                      <span
                        style={{
                          flexShrink: 0,
                          fontFamily: "var(--font-mono)",
                          fontSize: "11px",
                          color: isActive
                            ? "var(--accent-rust)"
                            : "var(--ink-muted)",
                          padding: "2px 6px",
                          borderRadius: "4px",
                          border: "1px solid var(--border-subtle)",
                          background: "var(--bg-canvas)",
                          whiteSpace: "nowrap",
                        }}
                      >
                        {item.badge}
                      </span>
                    </button>
                  );
                })}
              </div>
            ))
          )}
        </div>

        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            alignItems: "center",
            justifyContent: "space-between",
            gap: "8px",
            padding: "8px 12px",
            borderTop: "1px solid var(--border-subtle)",
            background: "var(--bg-canvas)",
            color: "var(--ink-muted)",
            fontFamily: "var(--font-label)",
            fontSize: "12px",
          }}
        >
          <span>↑↓ navigate · Enter open · Esc close</span>
          <span style={{ fontFamily: "var(--font-mono)", fontSize: "11px" }}>
            ⌘K / Ctrl+K
          </span>
        </div>
      </div>
    </div>
  );
}
