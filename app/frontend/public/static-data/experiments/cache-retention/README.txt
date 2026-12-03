Public coding-agent cache retention experiment

Reproduce with Python 3.11 or later in this directory:
  python -m pip install numpy ijson matplotlib
  python fetch_trace.py trace-cache
  python replay.py trace-cache .
  python plot.py

Frozen validation on June 2–6: place validate_week.py, frozen-inputs.json,
serial-results.json and the original overlap-aware results.json alongside
the original replay and downloader. Run:
  python validate_week.py trace-cache --fetch
The runner checks frozen source hashes, downloads missing samples, verifies
raw sample hashes, excludes previously seen session IDs and writes
five-day-results.json. Preserve the original archive order and compare the
per-date sample hashes with the published results when reproducing the run.
See five-day-protocol.txt for the protocol recorded before scoring.

Data attribution: Banruo Liu, Haoran Qiu, Íñigo Goiri, Rodrigo Fonseca,
Ricardo Bianchini and Esha Choukse, "Agentic Coding in the Wild:
Characterizing GitHub Copilot Traces at Production Scale" (2026).
https://arxiv.org/abs/2608.00101
Microsoft AzurePublicDataset, public GitHub Copilot coding agent traces.
https://github.com/Azure/AzurePublicDataset/releases/tag/ghcp-coding-agent-2026
Source data license: CC BY 4.0. Sample hashes and contributing archive
members are in results.json. Raw traces are downloaded separately.

Method: first 1,000 records in archive order from each date. This deterministic
prefix is not a fresh random sample. Calibration is June 1 UTC. Holdout is
June 7 UTC. Session IDs are deduplicated across the two windows. Group calls
by session and anonymized model. A chain is excluded in full if its timing
or token data are invalid or it crosses a window boundary.
Each eligible chain starts cold. Input release timestamps denote call starts.

Merge overlapping half-open call intervals into busy periods using the maximum
finish so far. No idle charge accumulates within a busy period. Model a single
slot containing the unique last finisher's prompt plus completion positions
until next same-chain arrival, expiry or midnight, whichever comes first.
Skip a gap if the last finisher or next starter is tied. Only count distinct
calls participating in a scored boundary or final tail as qualified. Other
valid calls can establish timing without being counted as scored endpoints.
Charge the final idle tail too. At a timely return credit at most the next
call's recorded cached tokens, next prompt size, and preceding state size.
On returns touching a multi-call busy period the main estimate grants zero
credit. The sensitivity estimate grants the entire bounded proxy on these
returns. Both use the same single-slot residency. These are two attribution
scenarios conditional on this slot policy, not bounds on real fleet cost.
No credit at TTL=0. These are reuse proxies: no block hashes, cache ownership
or counterfactual hits are available. Calls can receive shared-prefix hits or
miss reusable tokens under the original system. No physical KV allocation,
capacity contention, tier offloading or queue feedback is simulated.

Maximize credited tokens minus idle token-seconds times a scenario price.
For each policy pair, the break-even price is incremental credit divided
by incremental residency. results.json uses prefill-token equivalents per
ONE idle token-second. The figure and chat use the price per 1,000.
Copy serial-results.json beside replay.py. It pins the original sample hashes,
prices and winners (from the serial calibration). The overlap-aware rerun
keeps these prices and the original holdout, which was inspected previously.
Session bootstrap intervals resample the eligible sessions within each date
1,000 times. They exclude sampling bias, proxy uncertainty and day-to-day
variation. Session length subgroups describe realized demand and are not
available in advance. Cross-date disagreement bands are post-hoc diagnostics.

Partner validation: instrument actual reusable KV blocks, fan-out and model
routing; measure marginal prefill cost and the opportunity cost of occupied
HBM under representative concurrency. Compare incumbent eviction and serving
planner against the recommended policy under matched arrivals. Attach all
attempt costs, patch acceptance, review/rework, and deadline outcomes to each
submitted task. Use a limited prospective trial when changed latency alters
the agent trajectory. Predeclare gain and quality floors before evaluation.
