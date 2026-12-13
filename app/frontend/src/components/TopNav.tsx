import { useCallback, useState } from "react";
import { href } from "../api/client";
import { CommandPalette } from "./CommandPalette";
const routes = [
  ["/", "Coding-agent decisions"],
  ["/decisions", "Decision review"],
  ["/papers", "Papers & findings"],
  ["/lab", "Tradeoff lab"],
  ["/planes", "Product planes"],
  ["/learn", "MML & podcasts"],
];
export function TopNav({
  path,
  dark,
  setDark,
  onSignOut,
}: {
  path: string;
  dark: boolean;
  setDark: (dark: boolean) => void;
  onSignOut?: () => void;
}) {
  const [paletteOpen, setPaletteOpen] = useState(false);
  const closePalette = useCallback(() => setPaletteOpen(false), []);
  const togglePalette = useCallback(() => setPaletteOpen((v) => !v), []);

  return (
    <>
      <header className="top">
        <a className="brand" href={href("/")}>
          AetherStack
        </a>
        <nav>
          {routes.map(([r, n]) => (
            <a
              aria-current={
                (r === "/" ? path === "/" : path.startsWith(r))
                  ? "page"
                  : undefined
              }
              href={href(r)}
              key={r}
            >
              {n}
            </a>
          ))}
        </nav>
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "flex-end",
            gap: "8px",
            marginLeft: "auto",
            flexWrap: "wrap",
          }}
        >
          <button
            type="button"
            aria-label="Open quick jump palette"
            onClick={() => setPaletteOpen(true)}
            style={{
              marginLeft: 0,
              padding: "0.35rem 0.6rem",
              fontSize: "0.85rem",
              whiteSpace: "nowrap",
            }}
          >
            Jump ⌘K
          </button>
          <button
            type="button"
            aria-label="Toggle color theme"
            onClick={() => setDark(!dark)}
            style={{ marginLeft: 0 }}
          >
            {dark ? "Light" : "Dark"}
          </button>
          {onSignOut && (
            <button type="button" onClick={onSignOut} style={{ marginLeft: 0 }}>
              Sign out
            </button>
          )}
        </div>
      </header>
      <CommandPalette
        open={paletteOpen}
        onClose={closePalette}
        onToggle={togglePalette}
        dark={dark}
        onToggleTheme={() => setDark(!dark)}
      />
    </>
  );
}
