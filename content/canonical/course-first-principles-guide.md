---
course: berkeley-ee290-scalable-ai-concepts-research
fundamental_limit: waiting_or_movement
review_status: draft_awaiting_meaning_review
claims_allowed: false
---

# Scalable AI Hardware & Systems From First Principles

> Scaling AI from one chip to ten thousand chips stops being a math problem and becomes a wiring, memory, and synchronization problem.

## Inter-Chip Wires and Synchronization — Not Raw Flops — Limit Giant Clusters
<!-- section:core -->
*Adding more chips only speeds up training and serving when communication overlaps cleanly with math and no straggler chip stalls the entire group.*

**The Question:** Why does doubling the number of AI chips in a cluster rarely cut training or serving time in half?

Inside one chip, math cores run blazingly fast. The moment a model grows too big for one chip, weights, activations, and updates must travel across copper cables and optical fibers between racks. If chips wait idly for neighbors to finish exchanging numbers — or if one slow chip holds up a global sync barrier — expensive silicon sits dark. Scalable AI engineering splits models along the exact axes that minimize wire traffic, overlaps network transfers with local math, and matches batch size to hardware memory roofs.

## Five Whys: From Idle Giant Clusters Down to Wire Bandwidth Limits
<!-- section:whys -->
*Five steps from expensive multi-rack clusters down to physical communication bounds.*

1. **Why does splitting a model across eight chips often run far slower than eight times one chip?**
   Every layer boundary forces chips to pause and exchange partial results over links that are much slower than on-chip memory.
2. **Why does one slightly slower chip or dropped packet drag down an entire training run?**
   Synchronous updates require every chip to finish before the next step starts, so the slowest worker sets the pace for all others.
3. **Why does overlapping communication with local math recover so much lost speed?**
   Sending finished layer updates across the network while the math cores compute the next layer hides wire wait behind useful work.
4. **Why do power delivery and cooling become binding walls at cluster scale?**
   Packing high-wattage chips tightly to shorten wire length concentrates heat and electric current into dense racks that push building power limits.
5. **What hard limit sits at the bottom?**
   Electrical signals take time and energy to cross wires between chips; scaling laws always hit a physical communication and power ceiling unless software minimizes bytes moved.

## Where Cluster Scaling Works — and Where It Stops
<!-- section:boundary -->
*The exact boundary between clean linear speedup and communication saturation.*

- **What Works Today:** Hybrid data, tensor, and pipeline splitting, overlapped collective transfers, compact low-bit communication, and fault-tolerant checkpointing.
- **Physical Reality:** Optical links across a data center hall carry far fewer bytes per second than stacked memory right beside a chip's cores, so keeping frequent exchanges local inside one server node is mandatory.
- **Where This Rule Stops:** For tiny single-user requests, splitting across more chips adds more network wait than compute gain, making smaller local deployments faster.
- **What Would Prove This Wrong:** If splitting a fixed small batch across ten times more chips over slow network links ran ten times faster with zero wire overhead, communication limits would not bind.

*Draft under human review.*
