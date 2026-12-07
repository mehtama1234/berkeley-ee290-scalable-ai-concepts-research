import { TopNav } from "./components/TopNav";
import { lazy, Suspense, useState, useEffect } from "react";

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
import { WelcomePage } from "./pages/WelcomePage";
import { DecisionReviewPage } from "./pages/DecisionReviewPage";
import "./styles/tokens.css";

const VisionaryPage = lazy(() => import("./pages/VisionaryPage").then((m) => ({ default: m.VisionaryPage })));
const PapersAtlasPage = lazy(() => import("./pages/PapersAtlasPage").then((m) => ({ default: m.PapersAtlasPage })));
const TradeoffLabPage = lazy(() => import("./pages/TradeoffLabPage").then((m) => ({ default: m.TradeoffLabPage })));
const PlaneDetailPage = lazy(() => import("./pages/PlaneDetailPage").then((m) => ({ default: m.PlaneDetailPage })));
const LearnStudioPage = lazy(() => import("./pages/LearnStudioPage").then((m) => ({ default: m.LearnStudioPage })));
type WorkbenchRouteData =
  | { route: "home"; health: Health; vision: Vision; findings: Findings }
  | { route: "papers"; vision: Vision; findings: Findings; papers: Paper[] }
  | { route: "lab"; vision: Vision; labs: Record<string, Lab> }
  | { route: "planes"; vision: Vision; findings: Findings; papers: Paper[]; labs: Record<string, Lab> }
  | { route: "learn"; mml: { packets: Summary[]; drive_url: string } };
function OfflineSnapshotNotice() {
  return isApiLive() ? null : <div className="integrity" role="note">
    <strong>Offline static snapshot · </strong>Research data is bundled; tenant operator actions require a live Workbench API.
  </div>;
}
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
  const route = path === "/" ? "home"
    : path === "/decisions" ? "decisions"
    : path === "/papers" ? "papers"
    : path === "/lab" ? "lab"
    : path.startsWith("/planes") ? "planes"
    : path === "/learn" ? "learn" : "unavailable";
  const data = useResult<WorkbenchRouteData | undefined>(async () => {
    switch (route) {
      case "home": {
        const [health, vision, findings] = await Promise.all([
          read<Health>("health"), read<Vision>("vision/planes"), read<Findings>("findings/summary"),
        ]);
        return { route, health, vision, findings };
      }
      case "papers": {
        const [vision, findings, result] = await Promise.all([
          read<Vision>("vision/planes"), read<Findings>("findings/summary"), read<{ papers: Paper[] }>("papers"),
        ]);
        return { route, vision, findings, papers: result.papers };
      }
      case "lab": {
        const [vision, labs] = await Promise.all([
          read<Vision>("vision/planes"), read<Record<string, Lab>>("labs"),
        ]);
        return { route, vision, labs };
      }
      case "planes": {
        const [vision, findings, result, labs] = await Promise.all([
          read<Vision>("vision/planes"), read<Findings>("findings/summary"),
          read<{ papers: Paper[] }>("papers"), read<Record<string, Lab>>("labs"),
        ]);
        return { route, vision, findings, papers: result.papers, labs };
      }
      case "learn":
        return { route, mml: await read<{ packets: Summary[]; drive_url: string }>("mml") };
      default:
        return undefined;
    }
  }, [route]);
  if (route === "decisions") {
    return <>
      <TopNav path={path} dark={dark} setDark={setDark} onSignOut={onSignOut} />
      <main><OfflineSnapshotNotice /><DecisionReviewPage trialActionPermissions={trialActionPermissions} /></main>
    </>;
  }
  if (route === "unavailable") return <>
    <TopNav path={path} dark={dark} setDark={setDark} onSignOut={onSignOut} />
    <main><h1>Page unavailable</h1></main>
  </>;
  if (!data || data.route !== route) return <main>Loading workbench…</main>;
  return (
    <>
      <TopNav path={path} dark={dark} setDark={setDark} onSignOut={onSignOut} />
      <main>
        {data.route !== "home" && <OfflineSnapshotNotice />}
        <Suspense fallback={<p>Loading view…</p>}>
          {data.route === "home" && <>
            <div className="integrity">
              {!isApiLive() && <strong>Offline static snapshot · </strong>}
              <span className={data.health.sha256_integrity_ok ? "ok" : "bad"}></span>
              SHA-256 {data.health.sha256_integrity_ok ? "verified" : "integrity failure"} · {data.health.papers_count} papers · {data.health.labs_count} labs · Draft MML
            </div>
            <VisionaryPage {...{ vision: data.vision, health: data.health, findings: data.findings, draftScope, trialActionPermissions }} />
          </>}
          {data.route === "papers" && <PapersAtlasPage {...{ vision: data.vision, papers: data.papers, findings: data.findings }} />}
          {data.route === "lab" && <TradeoffLabPage {...{ labs: data.labs, vision: data.vision }} initial={query.get("id")} />}
          {data.route === "planes" && <PlaneDetailPage {...{ vision: data.vision, papers: data.papers, labs: data.labs, findings: data.findings }} id={path.split("/")[2]} />}
          {data.route === "learn" && <LearnStudioPage packets={data.mml.packets} drive={data.mml.drive_url} initial={query.get("theme")} />}
        </Suspense>
      </main>
    </>
  );
}
