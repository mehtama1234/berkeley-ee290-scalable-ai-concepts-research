"""Render the measured break-even estimates and session-bootstrap intervals."""
import json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

root = Path(__file__).resolve().parent
data = json.loads((root/"results.json").read_text())["days"]
fig, ax = plt.subplots(figsize=(8,3.6), layout="constrained")
for day,offset,color,name in [("2026-06-01",.12,"#546877","June 1 calibration"),
                              ("2026-06-07",-.12,"#a44124","June 7 holdout")]:
    for i,pair in enumerate(["0-30","30-300"]):
        x = data[day]["pairwise_break_even"][pair]*1000
        lo,hi = [v*1000 for v in data[day]["session_bootstrap_95"][pair]]
        ax.errorbar(x,i+offset,xerr=[[x-lo],[hi-x]],fmt="o",capsize=4,color=color,
                    label=name if i==0 else None)
ax.set_xscale("log")
ax.set_xlim(.075,13)
ax.set_ylim(-.5,1.55)
ax.set_yticks([0,1],["30 seconds → evict","5 minutes → 30 seconds"])
ax.set_xticks([.1,.3,1,3,10],["0.1","0.3","1","3","10"])
ax.set_xlabel("Cost of 1,000 idle KV token-seconds in prefill-token equivalents")
ax.set_title("Where shorter retention overtakes longer retention",loc="left")
ax.grid(axis="x",alpha=.23)
ax.legend(loc="upper right",frameon=False)
for spine in ("right","top"):
    ax.spines[spine].set_visible(False)
fig.savefig(root/"break-even.png",dpi=180)
