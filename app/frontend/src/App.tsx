import { TopNav } from "./components/TopNav";
import { useState, useEffect } from "react";

import { base, isApiLive, read, readAuthSession, type TrialActionPermissions } from "./api/client";
import type {
  Health,
  Vision,
  Findings,
  Lab,
  Paper,
  Summary,
} from "./api/types";
import { useResult, WorkbenchErrorBoundary } from "./components/shared";
import { bearerToken, initializeOidc, signIn, signOut } from "./api/oidc";
import { VisionaryPage } from "./pages/VisionaryPage";
import { PapersAtlasPage } from "./pages/PapersAtlasPage";
import { TradeoffLabPage } from "./pages/TradeoffLabPage";
import { PlaneDetailPage } from "./pages/PlaneDetailPage";
import { LearnStudioPage } from "./pages/LearnStudioPage";
import { DecisionReviewPage } from "./pages/DecisionReviewPage";
import { WelcomePage } from "./pages/WelcomePage";
import "./styles/tokens.css";
export function App() {
  const [auth, setAuth] = useState<"loading" | "local" | "signed-out" | "signed-in" | "error">("loading");
  const [draftScope, setDraftScope] = useState("local");
  const [trialActionPermissions, setTrialActionPermissions] = useState<TrialActionPermissions>({
    can_record_operator_decision: true,
    can_report_outcomes: true,
    can_review_provider_packages: false,
  });
  useEffect(() => {
    initializeOidc().then(async (enabled) => {
      if (!enabled) { setDraftScope("local"); setAuth("local"); return; }
      if (!bearerToken()) { setAuth("signed-out"); return; }
      const session = await readAuthSession();
      setDraftScope(session.draft_scope);
      setTrialActionPermissions(session.trial_action_permissions);
      setAuth("signed-in");
    })
      .catch(() => setAuth("error"));
  }, []);
  useEffect(() => {
    const expired = () => setAuth("signed-out");
    window.addEventListener("aetherstack:auth-expired", expired);
    return () => window.removeEventListener("aetherstack:auth-expired", expired);
  }, []);
  if (auth === "loading") return <main>Checking sign-in…</main>;
  if (auth === "error") return <main><h1>Sign-in could not be completed</h1><button onClick={() => location.reload()}>Try again</button></main>;
  if (auth === "signed-out") return <WelcomePage onSignIn={() => void signIn().catch(() => setAuth("error"))} />;
  return <Workbench draftScope={draftScope} trialActionPermissions={trialActionPermissions} onSignOut={auth === "signed-in" ? () => { signOut(); location.reload(); } : undefined} />;
}

function Workbench({ draftScope, trialActionPermissions, onSignOut }: { draftScope: string; trialActionPermissions: TrialActionPermissions; onSignOut?: () => void }) {
  return <WorkbenchErrorBoundary>
    <WorkbenchContent draftScope={draftScope} trialActionPermissions={trialActionPermissions} onSignOut={onSignOut} />
  </WorkbenchErrorBoundary>;
}

function WorkbenchContent({ draftScope, trialActionPermissions, onSignOut }: { draftScope: string; trialActionPermissions: TrialActionPermissions; onSignOut?: () => void }) {
  const [dark, setDark] = useState(() =>
    localStorage.getItem("theme")
      ? localStorage.theme === "dark"
      : matchMedia("(prefers-color-scheme: dark)").matches,
  );
  const [hash, setHash] = useState(location.hash);
  useEffect(() => {
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    localStorage.theme = dark ? "dark" : "light";
  }, [dark]);
  useEffect(() => {
    const change = () => setHash(location.hash);
    window.addEventListener("hashchange", change);
    return () => window.removeEventListener("hashchange", change);
  }, []);
  const url = new URL(
      hash.startsWith("#/")
        ? hash.slice(1)
        : "/" + location.pathname.slice(base.length) + location.search,
      location.origin,
    ),
    path = url.pathname,
    query = url.searchParams;
  const data = useResult(async () => {
    const health = await read<Health>("health");
    const [vision, findings, papers, labs, mml] = await Promise.all([
      read<Vision>("vision/planes"),
      read<Findings>("findings/summary"),
      read<{ papers: Paper[] }>("papers"),
      read<Record<string, Lab>>("labs"),
      read<{ packets: Summary[]; drive_url: string }>("mml"),
    ]);
    return { health, vision, findings, papers: papers.papers, labs, mml };
  }, []);
  if (!data) return <main>Loading workbench…</main>;
  const { health, vision, findings, papers, labs, mml } = data;
  return (
    <>
      <TopNav path={path} dark={dark} setDark={setDark} onSignOut={onSignOut} />
      <main>
        <div className="integrity">
          {!isApiLive() && <strong>Offline static snapshot · </strong>}
          <span className={health.sha256_integrity_ok ? "ok" : "bad"}></span>
          SHA-256{" "}
          {health.sha256_integrity_ok ? "verified" : "integrity failure"} ·{" "}
          {health.papers_count} papers · {health.labs_count} labs · Draft MML
        </div>
        {path === "/" ? (
          <VisionaryPage {...{ vision, health, findings, draftScope, trialActionPermissions }} />
        ) : path === "/papers" ? (
          <PapersAtlasPage {...{ vision, papers, findings }} />
        ) : path === "/decisions" ? (
          <DecisionReviewPage trialActionPermissions={trialActionPermissions} />
        ) : path === "/lab" ? (
          <TradeoffLabPage {...{ labs, vision }} initial={query.get("id")} />
        ) : path.startsWith("/planes") ? (
          <PlaneDetailPage
            {...{ vision, papers, labs, findings }}
            id={path.split("/")[2]}
          />
        ) : path === "/learn" ? (
          <LearnStudioPage
            packets={mml.packets}
            drive={mml.drive_url}
            initial={query.get("theme")}
          />
        ) : (
          <h1>Page unavailable</h1>
        )}
      </main>
    </>
  );
}
