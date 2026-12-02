Public coding-agent cache retention experiment

Reproduce with Python 3.11 or later in this directory:
  python -m pip install numpy ijson matplotlib
  python fetch_trace.py trace-cache
  python replay.py trace-cache .
  python plot.py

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
or token data are invalid, any calls overlap, or it crosses a window boundary.
Each eligible chain starts cold. Input release timestamps denote call starts.

After each call, provisionally retain prompt plus completion token positions
until next same-chain start, expiry or midnight, whichever comes first.
Charge the final idle tail too. At a timely return credit at most the next
call's recorded cached tokens, next prompt size, and preceding state size.
No credit at TTL=0. These are reuse proxies: no block hashes, cache ownership
or counterfactual hits are available. Calls can receive shared-prefix hits or
miss reusable tokens under the original system. No physical KV allocation,
capacity contention, tier offloading or queue feedback is simulated.

Maximize credited tokens minus idle token-seconds times a scenario price.
For each policy pair, the break-even price is incremental credit divided
by incremental residency. results.json uses prefill-token equivalents per
ONE idle token-second. The figure and chat use the price per 1,000.
Prices for prediction are half and twice the calibration 30-to-300-second
switch, and twice its 0-to-30-second switch. Fit and freeze before holdout.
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
