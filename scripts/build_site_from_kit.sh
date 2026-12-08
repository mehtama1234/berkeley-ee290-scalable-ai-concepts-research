#!/usr/bin/env bash
# Builds the website start page (site/index.html), one page for each unit, a sources page and the assets
# from the signal-desk-ui kit.
# Usage: scripts/build_site_from_kit.sh /path/to/signal-desk-ui
# The kit checkout needs its packages installed (npm ci). The older pages stay in site/; the start page lists
# earlier-index.html and the pages its menu links to under "Earlier notes".
set -euo pipefail

KIT="${1:?Usage: scripts/build_site_from_kit.sh /path/to/signal-desk-ui}"
KIT="$(cd "$KIT" && pwd)"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SET="courses/berkeley-ee290"
OUT_DIR="site"   # the publish folder inside this repo: site, or site/<set> when several sets share a repo

[ -f "$KIT/scripts/site-export-cli.tsx" ] || { echo "$KIT is not a signal-desk-ui checkout with the site exporter." >&2; exit 1; }
[ -d "$KIT/node_modules" ] || { echo "Run npm ci in $KIT first." >&2; exit 1; }
mkdir -p "$HERE/$OUT_DIR"

# The older pages and their titles, in the order the start page lists them: the earlier start page, then the
# pages its menu links to, then the earlier sources page.
LIST="$(mktemp)"
trap 'rm -f "$LIST"' EXIT
python3 - "$HERE/$OUT_DIR" > "$LIST" <<'PY'
import json, re, sys
from pathlib import Path
site = Path(sys.argv[1])
made = re.compile(r"^(index|sources|unit-\d+|theme-\d+|page-\d+)\.html$")
order = []
start = site / "earlier-index.html"
if start.exists():
    order.append(start.name)
    head = start.read_text(encoding="utf-8", errors="replace")
    nav = re.search(r"<nav\b.*?</nav>", head, re.S)
    for href in re.findall(r'href="([^"#?]+\.html)"', nav.group(0) if nav else head):
        if "/" not in href and not made.match(href) and (site / href).exists() and href not in order:
            order.append(href)
if (site / "earlier-sources.html").exists() and "earlier-sources.html" not in order:
    order.append("earlier-sources.html")
out = []
for name in order[:12]:
    m = re.search(r"<title>([^<]*)</title>", (site / name).read_text(encoding="utf-8", errors="replace"))
    out.append({"href": name, "title": (m.group(1) if m else name).strip()})
print(json.dumps(out, indent=2))
PY

COMMIT="$(git -C "$KIT" rev-parse HEAD)"
# SD_EARLIER_PAGES: a JSON list of the pages kept under earlier/ (written by sites:build in the kit); it adds earlier/index.html.
EXTRA=()
if [ -n "${SD_EARLIER_PAGES:-}" ]; then EXTRA+=(--earlier-pages "$SD_EARLIER_PAGES"); fi
if [ "$(python3 -c 'import json,sys; print(len(json.load(open(sys.argv[1]))))' "$LIST")" -gt 0 ]; then
  ( cd "$KIT" && npm run --silent site:export -- "$SET" --out "$HERE/$OUT_DIR" --earlier "$LIST" ${EXTRA[@]+"${EXTRA[@]}"} --commit "$COMMIT" )
else
  ( cd "$KIT" && npm run --silent site:export -- "$SET" --out "$HERE/$OUT_DIR" ${EXTRA[@]+"${EXTRA[@]}"} --commit "$COMMIT" )
fi
echo "Built $HERE/$OUT_DIR from signal-desk-ui $COMMIT. Open $OUT_DIR/index.html."
