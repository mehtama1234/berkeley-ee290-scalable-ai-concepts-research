# Why Training Giant Models Demands Synchronized Machine Fleets and Honest Counters

## Evidence Pinning and Review Boundary

- **Pinned Source:** `raw-material/auto-ingested/lecture11.txt` (`https://scalable-ai.eecs.berkeley.edu/F2026/assets/lecture_slides/lecture11.pdf`, 50 slides, Matt Nightingale and Sean Smith, Fall 2026)
- **Pinned Source SHA-256:** `31cb6142bbe9e848571882fadb30a16372824d2d3067dd07d51cdb3f59d16519`
- **Inspection Scope:** `complete_source_read`
- **Review Status:** `draft_awaiting_meaning_review`
- **Claims Allowed:** `false`
- **Production Authorized:** `false`

---

## Why One Machine Hits Two Hard Walls Before Training Finishes

A single accelerator chip holds 80 gigabytes of fast memory. One eight-chip server holds 640 gigabytes, and four newer superchips hold 1,152 gigabytes. Frontier models exceed that memory footprint during training.

Raw math speed creates a second wall. One H100 chip executes 1,979 trillion low-precision math operations per second. A multi-trillion-item training dataset still takes far too long on one machine.

Operators split work across a fleet in two distinct ways. The first way adds both machines and data together so each chip processes a separate slice of examples. The second way splits one fixed model across many chips.

Adding machines and data together scales nearly linearly when the network stays fast. Splitting one fixed model across more chips hits Amdahl's law. Any serial step or slow network link caps total speedup.

---

## Why Wire Speed Separates Tight Model Splits From Wide Data Splits

Data movement speed drops sharply as signals travel farther from the compute silicon. Local chip memory moves 3,350 gigabytes per second, which is 67 times the cross-rack baseline.

Direct links inside one server tray move 900 gigabytes per second, which is 18 times the cross-rack baseline. Cross-rack fabric links move 400 gigabytes per second in the lecture comparison.

Rack-scale switch domains expand that fast inner zone from 8 chips to 72 chips. Engineers keep tight model splits inside this fast domain whenever possible.

Traffic between racks travels over an East-West fabric built for direct chip-to-chip memory copies. Direct copies skip the host operating system to cut delay. The lecture lists three common fabrics at 200 gigabytes per second per chip:

- **InfiniBand:** under 1 microsecond latency over fiber.
- **RoCEv2:** 2 to 5 microseconds latency over Ethernet.
- **EFA:** 10 to 15 microseconds latency on AWS.

Traditional clusters wire racks in a three-tier fat tree of endpoints, leaf switches, and spine switches. Newer liquid-cooled mega-nodes use block or Dragonfly layouts. Those layouts skip traditional switches and group fixed blocks of 18 units.

---

## Why One Training Job Touches Four Different Storage Tiers

No single storage layer is both fastest and largest. A training run therefore spans four tiers traded along speed, sharing, and durability:

- **Local scratch drives:** 14 gigabytes per second per node for temporary caches and builds on one machine.
- **Shared network filesystem:** 0.5 to 2.5 gigabytes per second for team folders and small shared datasets.
- **Parallel distributed filesystem:** 3 to 10 gigabytes per second for active multi-node training reads and checkpoint writes.
- **Object store:** 0.1 to 0.5 gigabytes per second per node, scaling linearly for durable long-term archives.

User identities live in a central directory, and shared folders use standard owner, group, and other permissions. No regular user holds administrator rights on cluster nodes.

---

## Why Hardware Drivers Break Portable Jobs at Large Scale

A cluster node runs five stacked software layers from provider hardware up to researcher code. The top layer is a container image holding the model, framework, collective library, and user-space math libraries.

Researchers control only that container image. Everything that touches physical hardware lives below it in the host kernel. That lower layer holds the chip driver, direct-network memory modules, network card driver, and filesystem clients.

The container runtime injects host driver libraries into the container at startup. Kernel modules cannot be containerized. Mismatches between container libraries and host kernel drivers cause code that runs on one chip to hang at 512 chips.

---

## Why Training Schedulers Demand All-or-Nothing Machine Groups

A multi-node training job launches one process per chip across many servers. All processes must start together and meet at a network address to coordinate gradients.

Slurm fits this pattern natively. It allocates chips exclusively to one user and one job, treats nodes as replaceable, and places jobs inside one fast rack domain. It runs a startup script and cleanup script around every job.

Kubernetes was built for web services that scale individual containers up and down. Out of the box, it lacks all-or-nothing gang scheduling and a simple research job interface. Operators add external schedulers such as Volcano or Kai to fill that gap, gaining built-in resilience for serving and mixed reinforcement jobs.

---

## Why Operators Validate Silicon, Links, and Full Models Before Onboarding

Bringing up a fleet takes three ordered test phases before researchers log in:

1. **Hardware validation:** Dense matrix math tests check peak speed, thermal throttling, and silent data corruption. The lecture sample hits 339.45 trillion operations per second in 16-bit precision with zero errors across 1,000 runs. Collective network tests saturate chip-to-chip links up to 16 gigabytes and verify bus bandwidth near 480 gigabytes per second.
2. **Functional validation:** Operators verify logins, scheduler rules, container setup, and network storage throughput.
3. **Workload validation:** Full pre-training stress runs on 8-billion, 56-billion, and larger models expose slow chips, filesystem locks, and bad images that microbenchmarks miss. External benchmarks such as MLPerf Training v6.0 compare the fleet against 95 published systems from 24 organizations.

---

## Why Outer Activity Percentages Hide Stalled Chips

Fleet capacity shrinks at every layer of the efficiency cascade. In the lecture example, 100 percent of contracted nodes yield 96 percent healthy allocatable nodes. Ninety percent of allocatable nodes run active jobs, and 80 percent of occupied chips report activity.

The outer activity counter most teams quote hides severe waste. In the lecture table, that outer counter reads 100 percent across four completely different states:

- **Healthy matrix step:** 0.94 compute-unit activity, 0.61 matrix-engine activity, and 0.42 memory activity.
- **Memory-bound step:** 0.88 compute-unit activity, 0.03 matrix-engine activity, and 0.87 memory activity.
- **Link transfer in flight:** 0.22 compute-unit activity, 0.00 matrix-engine activity, and 310 gigabytes per second over fast links.
- **Stalled on a slow machine:** 0.18 compute-unit activity, 0.00 matrix-engine activity, and 0.02 memory activity while spinning in a wait loop.

Operators combine matrix-engine utilization, normalized power draw, and 95th-percentile memory usage to diagnose the true bottleneck. Low matrix utilization with high power means non-matrix work such as memory traffic or data loading. Low matrix utilization with low power means the chip sits idle.

Idle waste tracks any allocated chip sitting at exactly zero percent activity for five straight minutes. Startup scripts write each job identifier to disk so telemetry collectors tag every hardware counter with the exact job running on that chip.

---

## Why Unknown Failures Quietly Inflate Reliability Numbers

When a job exits with an error, the user sees one generic exit line. The platform must inspect four separate streams to find the first mover: job logs, system logs, kernel logs, and scheduler records.

In the lecture trace, a kernel hardware error fired 40 seconds before the collective network timed out across 511 processes. Ordering timestamps assigns the crash to hardware rather than user code.

Cluster reliability is measured as mean time between interruptions, not single-part failure time. The formula divides occupied chip-hours by unique jobs killed by hardware. With 145,000 occupied chip-hours and 12 hardware-killed jobs in a week, the fleet averages 12,100 chip-hours between interruptions. A 512-chip job burns 512 chip-hours every hour, so it hits a hardware interruption roughly once a day.

Unattributed failures distort that headline number. A hardware crash labeled unknown stays out of the denominator while its chip-hours remain in the numerator. That accounting error makes an unhealthy fleet look reliable.

End-to-end training progress multiplies three goodput fractions. Scheduling goodput divides running time by running plus queue time. Runtime goodput removes warmup, restarts, and pauses. Program goodput divides useful math by peak hardware math.

---

## Five-Whys Causal Chain Down to the Fundamental Limit

1. **Why do frontier pre-training runs lose large fractions of paid cluster capacity even when outer chip-activity dashboards read 100 percent?**
   Because synchronous multi-node training stalls every fast chip whenever a single slow node, mismatched kernel driver, or hardware fault delays a collective exchange.
2. **Why does one stalled chip make the outer activity dashboard still read 100 percent?**
   Because the outer counter only checks whether any kernel is loaded on the chip, so a spin-waiting network kernel looks identical to dense matrix math.
3. **Why does one chip waiting on a network exchange stall hundreds of other chips at once?**
   Because model and data splits require all participating processes to finish each collective barrier before the next training step can begin.
4. **Why can operators not simply avoid cross-chip and cross-rack exchanges during frontier training?**
   Because a single chip holds only 80 gigabytes of memory and finite math throughput, forcing parameters and batches across hundreds of chips separated by slower wires.
5. **Why does moving data across those wires cap strong scaling and turn hardware faults into fleet-wide pauses?**
   Because link bandwidth drops 67 times from local memory to cross-rack cables. Every synchronized step must wait for the slowest wire or chip to finish.

- **Fundamental Limit:** `waiting_or_movement` (physical bandwidth drop across memory, tray, and rack boundaries plus barrier waiting across synchronized nodes).

---

## Concrete Disproof Test

Take a healthy 512-chip pre-training job and inject a deterministic 200-millisecond delay on one network link or one chip's memory clock. Record both the outer utilization counter and the matrix-engine active ratio across all 512 chips.

If the outer counter drops proportionally while step time stays unchanged, this causal explanation is wrong. The explanation predicts that step time jumps on all 512 chips, matrix-engine activity falls sharply, and the outer counter remains near 100 percent during spin-waits.

---

## Everyday Words Mapped to Formal Engineering Names

| Everyday Phrase Used Above | Formal Engineering Name |
| --- | --- |
| Accelerator chip | GPU (e.g., H100, GB300) |
| Fast local chip memory | HBM (High Bandwidth Memory) |
| Direct intra-tray fast links | NVLink and NVSwitch |
| Cross-rack direct chip-to-chip copy | GPUDirect RDMA over InfiniBand, RoCEv2, or EFA |
| Adding machines and data together | Data Parallelism (DP) / Weak Scaling (Gustafson's Law) |
| Splitting one fixed model across chips | Model Parallelism (TP, PP) / Strong Scaling (Amdahl's Law) |
| All-or-nothing machine group scheduling | Gang Scheduling (Slurm, Volcano, Kai) |
| Outer chip activity percentage | `DCGM_FI_DEV_GPU_UTIL` |
| Matrix-engine active fraction | `DCGM_FI_PROF_PIPE_TENSOR_ACTIVE` / Overall FLOP Utilization (OFU) |
| Useful forward and backward math fraction | Model FLOP Utilization (MFU) vs Hardware FLOP Utilization (HFU) |
| Average chip-hours between job crashes | Hardware Mean Time Between Interruptions (HW MTBI) |
| End-to-end useful training fraction | ML Productivity Goodput (Scheduling x Runtime x Program) |
