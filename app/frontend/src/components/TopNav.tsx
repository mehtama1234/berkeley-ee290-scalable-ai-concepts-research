import { href } from "../api/client";
const routes = [
  ["/", "Coding-agent decisions"],
  ["/papers", "Papers & findings"],
  ["/lab", "Tradeoff lab"],
  ["/planes", "Product planes"],
  ["/learn", "MML & podcasts"],
];
export function TopNav({
  path,
  dark,
  setDark,
}: {
  path: string;
  dark: boolean;
  setDark: (dark: boolean) => void;
}) {
  return (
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
      <button aria-label="Toggle color theme" onClick={() => setDark(!dark)}>
        {dark ? "Light" : "Dark"}
      </button>
    </header>
  );
}
