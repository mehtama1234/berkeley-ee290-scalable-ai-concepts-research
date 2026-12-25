# Every AI Bottleneck Traces to Six Physical Limits Across Five Engineering Planes

> **Evidence and governance boundary:** Every topic, equation, and number below is pinned to local files in this repository. Those files are `research/deep-surveys/`, `mml/`, `labs/lab01`–`lab13`, `site/unit-1.html`–`unit-8.html`, and `data/exports/lab-verification-results.json`. All 12 plain-language concept packets (`mml/`) remain `draft_awaiting_meaning_review` with `claims_allowed: false`. All lab numbers come from fixed-input Zero-GPU math scripts, not live multi-server runs. All external identity, data-rights, custody, held-out test, and production approval gates remain `false` (`production_authorized: false`).

---

## Four Physical Facts Explain Why Fast AI Chips Still Stall

An AI text system predicts the next piece of text from the text it already read. Four plain physical facts explain almost every problem in this field.

1. **Word pieces (tokens):** The system splits text into short chunks of characters or whole words. Every input prompt and every output reply is a list of these word pieces.
2. **Stored learned numbers (weights):** During training, the system adjusts billions of numbers stored in chip memory. To predict one word piece, the chip multiplies your input numbers by those stored numbers.
3. **Reading a prompt vs. writing a reply:** Reading your input prompt happens all at once. The chip multiplies many word pieces together and stays busy. Writing a reply happens one word piece at a time. Each new word piece reads billions of stored numbers from main chip memory. It also reads a saved summary of every earlier word piece (the key-value or `KV` cache).
4. **Six physical and design limits govern every trade-off:**
   - **Waiting or data movement (`waiting_or_movement`):** Chips finish math far faster than memory wires and cables deliver bytes.
   - **Fixed memory or capacity walls (`boundary_constraint`):** Chip memory fills up with stored weights, training state, or saved chat history.
   - **Limited fresh examples (`sample_support`):** Repeating the same training text loses value. Prompts that always fail teach nothing.
   - **Missing or blurred signal (`information`):** Long raw logs bury useful facts. Plain update steps miss flat directions in the math.
   - **Delayed or missing checks (`feedback_or_delay`):** Unchecked multi-step jobs multiply errors. Slow workers delay learning updates.
   - **Proxy checks that diverge from the real goal (`incentive_or_proxy_gap`):** A single refusal rule or noisy grader can be tricked while real risk stays.

---

## Five Engineering Planes, Eight Course Units, and Thirteen Verified Labs Map the Entire Stack

| Plane | Illustrated Course Unit | Core Question ("Why?") | Plain-Language Topics (Engineering Names) | Fundamental Limit | Pinned Surveys (`sha256` prefix) & Labs |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Plane 1: Chip Memory Movement & Block-by-Block Math** | `site/unit-1.html` — *Why does a fast chip sit waiting?* | Why do fast chips use under 1% of their math speed on small batches, and why do fused block calculations cut memory traffic without changing the answer? | Math-to-byte balance point (roofline ridge point), main chip memory (`HBM`) vs. fast on-chip memory (`SRAM`), block-by-block attention (FlashAttention), wasted zero-padding in grouped matrix multiplies (`GEMM`), tile-aligned rounding and overlap (SonicMoE) | `waiting_or_movement` | `roofline-io-and-kernel-tiling.md` (`af0f6422`), `sonicmoe-io-tile-roofline.md` (`41b515df`); `lab01`, `lab10` |
| **Plane 2A: Shrinking Saved History & Sparse Experts** | `site/unit-2.html` — *Why can a smaller model still fill the memory?* | Why does long conversation history fill chip memory faster than stored weights, and how do compressed history and selective sub-networks separate math from memory? | Standard vs. grouped vs. compressed shared history (`MHA`, `GQA`, `MLA`), mixed short-window and summary attention (hybrid attention), selective sub-networks (fine-grained `MoE`), bias-only load balancing, 8-bit floating-point training (`FP8`) | `boundary_constraint`, `waiting_or_movement` | `moe-latent-kv-and-sparse-long-context.md` (`2feb0cfb`), `deepseek-v3-mla-moe-fp8.md` (`8517f0f9`); `lab02`, `lab11` |
| **Plane 2B: Multi-Machine Splitting & Network Links** | `site/unit-3.html` — *Why can more machines make training slower?* | Why does splitting one layer across servers stall on cable delay, and how do memory splitting and small batch pipelines trade memory against idle gaps? | Fixed training state, data splitting (`DP`), sharded state splitting (`FSDP`/`ZeRO`), layer-width splitting (`TP` on direct chip links `NVLink` vs. server cables `InfiniBand`), stage-by-stage splitting (`PP`), expert splitting (`EP`) | `waiting_or_movement`, `boundary_constraint` | `multi-dimensional-parallelism-and-communication.md` (`cde78e98`); `lab03` |
| **Plane 2C: Model Size, Training Length & Update Rules** | `site/unit-4.html` — *Why do teams train smaller models for longer?* | Why does training-only sizing misprice models served trillions of times, why does repeated text lose value, and why do matrix update rules beat single-number steps? | Train-plus-serve sizing (inference-aware scaling), test-time search trade-offs (Beyond-Chinchilla `T²`), repeated-pass decay (epochs), matrix-equalized update rules (Muon, `MARS`/`MARS-M`), 4-bit stored weights (`W4A16`) vs. checked retries (`pass@k`) | `sample_support`, `information`, `boundary_constraint` | `pretraining-data-scaling-and-matrix-optimizers.md` (`4d3ffa9f`), `beyond-chinchilla-t2-scaling.md` (`bdc0830f`), `mars-muon-optimizers.md` (`b4372df8`); `lab04`, `lab09`, `lab12`, `lab13` |
| **Plane 3: Teaching Models to Reason From Checked Answers** | `site/unit-5.html` — *Why is teaching a model to reason mostly a waiting problem?* | Why do lockstep reasoning runs leave over 80% of chips idle waiting for one slow answer, and why do extreme prompts produce zero learning signal? | Learning from automatic checks (`RLVR`), slow-answer stragglers, lockstep vs. decoupled length-capped runs, all-tied group collapse (`GRPO`), medium-difficulty prompt selection, off-peak chip leasing | `waiting_or_movement`, `feedback_or_delay`, `sample_support` | `posttraining-rlvr-and-reasoning-inference.md` (`69de355e`); `lab05` |
| **Plane 4: Splitting Prompt Reading From Word Writing** | `site/unit-6.html` — *Why does one long prompt make everyone else's chat stutter?* | Why does reading one long prompt pause every active reply on a shared chip, when does slow cabling break the split, and why does a single-threaded Python router starve chips? | Splitting prompt reading (prefill) from word writing (decode), tail pauses between words (`ITL`), fast 400G direct memory links (`RDMA`) vs. 10G Ethernet, shared-prefix routing, multi-threaded Go routing (no `GIL`), live priority preemption, shadow copies | `waiting_or_movement`, `boundary_constraint` | `disaggregated-inference-and-kv-serving.md` (`f1d559bb`); `lab06`; `services/router-go/` |
| **Plane 5A: Multi-Step Tool Loops & Cost Tracking** | `site/unit-7.html` — *Why does a long agent job fail when each step is usually right?* | Why does 90% per-step reliability drop to 12.2% over 20 unchecked steps, and why does pasting raw tool logs into every turn multiply cost? | Multiplying step error rates ($p^T$), test-checked retry loops, rolling summary compression (context compaction), full retry-inclusive cost tracking, automatic rollback switches (circuit breakers) | `feedback_or_delay`, `information` | `context-engineering-and-harness-design.md` (`d874ea5f`); `lab07`; `app/backend/shadow_evaluator.py` |
| **Plane 5B: Layered Safety, Tamper Resistance & Audit Custody** | `site/unit-8.html` — *Why is a model's refusal not enough to keep it safe?* | Why does a single refusal habit fail against encoded text, hidden instructions, and retraining, and why do local hashes not prove external audit custody? | Four-layer runtime checks (trick-prompt, encoding, retrieved-text isolation, tool allowlists), tamper-resistant weights (`TAR`) vs. normal-task cost, write-once storage (`WORM` Object-Lock) and signed key envelopes (`KMS`) | `incentive_or_proxy_gap`, `boundary_constraint` | `deployment-guardrails-and-open-weight-safety.md` (`d40f3ec5`); `lab08`; `services/guardrails/`, `services/audit_retention/` |

---

## Physical Mechanisms, Engineering Solutions, and Verified Breakpoints Across Every Plane

### Why Fast Chips Sit Mostly Idle Until Block-Aligned Math Routines Cut Memory Trips

- **Plane 1 — What is physically happening:** A modern graphics chip has two main memory levels. Main chip memory (High-Bandwidth Memory, or `HBM`) is large but slower to read. Tiny on-chip scratch memory (`SRAM`) sits beside the math units and feeds them fast. Every step loads numbers from main memory, computes, and writes results back.
- **Why this is a problem:** Math units finish calculations hundreds of times faster than main memory delivers bytes. Serving one user loads billions of weights for a tiny bit of math. Almost all math units sit idle. Standard attention also writes a giant score table to main memory. Sparse specialist layers waste math blocks on empty zero-padding.
- **Why it is hard:** You cannot drop math steps without changing the final answer. Simple software writes every intermediate table back to slow main memory. Uneven word-piece counts across specialist sub-models also fail to match fixed hardware block sizes.
- **Why the solution works:**
  1. **Block-by-block fused attention (FlashAttention):** Load small query, key, and value blocks into fast on-chip scratch memory. Track running normalization totals on chip. The full score table never touches main memory, and the math stays exact.
  2. **Block-aligned rounding and overlap (SonicMoE):** Round each specialist's word-piece count to match hardware block sizes. Fetch the next block of weights while computing the current block. Fewer math cycles go to zero-padding, and fewer intermediate values need storage.
- **Where it breaks (disproof condition):** Large batches (`M >= 1024`) already hit **100%** chip math use (`lab01`). Very short prompts already fit inside fast on-chip memory. In both cases, extra block-splitting adds code complexity with zero time saved.
- **Verified local lab numbers (`lab01`, `lab10`):**
  - H100 balance point (ridge point): **295.2** math operations per byte (`lab01`).
  - Small-batch matrix multiply (`M = 1`): chip math use drops to **0.3%** (`lab01`).
  - Standard single-head attention at 32k word pieces: writes a **2.0 GiB** score table (`lab01`).
  - Block-by-block fused attention (FlashAttention): keeps quadratic score tables inside fast on-chip scratch memory instead of writing them to slow main memory (`lab01`).
  - Sparse specialist grouped matrix multiplies: waste **43.3%** of block math (`lab01`) and **9.86%** padded word pieces (`lab10`).
  - Block-aligned rounding and overlap (SonicMoE): aligns routed word counts to hardware block edges so zero-padding drops and memory fetches hide behind live math (`lab01`, `lab10`).

---

### Specialist Sub-Models, Compressed Chat Notes, and Server Links Govern Model Scale and Lifetime Cost

#### Compressing Saved Chat History Shrinks Memory While Bias-Only Routing Removes Penalty Drift

- **Plane 2A — What is physically happening:** While writing a reply, the model stores a numeric summary for every earlier word piece (the `KV` cache). That avoids re-reading the whole chat on every new word. In selective-expert models (Mixture of Experts, or `MoE`), a router sends each word piece to only a few sub-networks.
- **Why this is a problem:** On long chats, saved history grows with length and fills chip memory faster than weights. Selective-expert models still hold every expert's weights in chip memory. If too many words route to one expert, other workers wait for that slow expert.
- **Why it is hard:** Deleting old history loses facts from earlier in the prompt. Adding penalty terms to force even expert usage fights the main text-prediction goal and leaves leftover error.
- **Why the solution works:**
  1. **Compressed shared history and mixed attention (`MLA` and hybrid attention):** Project history into a smaller shared vector before saving it (Multi-Head Latent Attention, `MLA`). Or pair short local windows with compact running summaries (hybrid attention). Both shrink stored bytes per word piece so many long chats fit on one chip.
  2. **Bias-only load balancing and 8-bit math (`FP8`):** Adjust small routing bias offsets between steps instead of adding a competing loss penalty. Load evens out without distorting text predictions. Using 8-bit floating-point math (`FP8`) further shrinks memory traffic during training.
- **Where it breaks (disproof condition):** Sparse experts cannot save memory if all stored weights do not fit on the chip. Heavy history compression fails when a task needs exact recall of every fine detail in a long prompt.
- **Verified local lab numbers (`lab02`, `lab11`):**
  - Standard full attention (`MHA`) at 128k word pieces: **240.0 GiB** of saved history (`lab02`). That leaves **0** concurrent sessions in a 40 GiB budget.
  - Compressed shared history (`MLA`): projects per-head notes into one low-rank shared vector before saving, freeing chip memory for far more concurrent long chats (`lab02`, `lab11`).
  - Mixed short-window and summary attention (hybrid attention): drops saved history to **3.05 GiB** (`lab02`). That fits **13** concurrent 128k sessions.
  - Selective experts (`MoE`, 30B total / 3B active): cuts active math **10.0×** (`lab02`). All **55.9 GiB** of weights stay in chip memory, and skewed routing causes a **2.31×** slow-worker wait (`lab02`).
  - Bias-only load balancing (auxiliary-loss-free): cuts leftover objective error from **0.16** to **3e-6** (`lab11`).

#### Matching Multi-Machine Splits to Physical Cable Speed Stops Cross-Server Stalls

- **Plane 2B — What is physically happening:** Training stores weights, gradients, and optimizer running states—far more bytes than one chip holds. Teams split work across five axes. They copy the model across data (`DP`), split stored state (`FSDP`/`ZeRO`), and slice single layers (`TP`). They also chain layers in stages (`PP`) and place experts on separate chips (`EP`).
- **Why this is a problem:** Splitting one layer across separate servers forces chips to send partial sums over cables on every layer. When sending takes longer than math, adding machines slows training down. Stage-by-stage pipelines also leave chips idle at batch start and end (pipeline bubbles).
- **Why it is hard:** Direct links inside one server (`NVLink`) move bytes far faster than cables between servers (`InfiniBand`). Every split lowers memory per chip but adds waiting time or cable traffic.
- **Why the solution works:** Match each split to physical cable speed. Keep layer-width splitting (`TP`) strictly inside one server over direct links (`NVLink`). Split fixed training state across many chips (`FSDP`) to stay under chip memory limits. Feed many small sub-batches (microbatches) into stage pipelines (`PP`) to shrink idle gaps.
- **Where it breaks (disproof condition):** Layer-width splitting (`TP`) across slow inter-server cables stalls right away. Stage-by-stage splitting (`PP`) wastes nearly half of chip time when batch counts stay small.
- **Verified local lab numbers (`lab03`):**
  - Fixed training state for a 70B model: **1,043.1 GiB** total (`lab03`).
  - Splitting state across 64 chips (`FSDP`): **16.3 GiB per chip**, fitting inside 80 GiB (`lab03`).
  - 8-way layer-width split (`TP`) over server cables (`InfiniBand`): cross-server synchronization wait exceeds layer math time, stalling chips on every layer (`lab03`). Direct intra-server links (`NVLink`) keep transfers inside the box.
  - 8-stage pipeline (`PP = 8`): small sub-batches (`M = 8`) waste **46.7%** of time in idle gaps (`lab03`). Raising to `M = 64` shrinks idle gaps to **9.9%**.

#### Training Smaller Models Longer and Equalizing Matrix Updates Cuts Lifetime Serving Compute

- **Plane 2C — What is physically happening:** Teams pick a model size, a training word-piece count, a pass count over text (epochs), and a weight update rule. After training, the model may serve trillions of word pieces. Teams can also compress stored weights to 4 bits (`W4A16`) or run checked retries (`pass@k`).
- **Why this is a problem:** Sizing a model only to minimize training math (Chinchilla balance) creates a costly model for daily serving. Repeating the same text across many passes yields shrinking gains. Plain per-number update rules stall along flat directions in weight space.
- **Why it is hard:** Total lifetime cost depends on future user traffic, not just training math. Fresh high-quality text is finite. Checking multiple answers only pays off when the checker reliably separates right from wrong.
- **Why the solution works:**
  1. **Train smaller models longer:** Spend extra training math on a smaller model. Every future user reply then reads fewer stored weights from chip memory.
  2. **Compress weights and verify compact attempts:** Store weights in 4 bits while keeping active math in 16 bits (`W4A16`). That cuts memory-read waits. Pair a smaller model with checked retries (`pass@k`) when an accurate verifier exists.
  3. **Equalize update directions:** Use matrix-level preconditioning and variance reduction (`Muon`, `MARS` / `MARS-M`). Weight updates then move steadily across both steep and flat directions.
- **Where it breaks (disproof condition):** Training a smaller model longer loses its advantage when lifetime serving volume is low (`<= 0.1T` word pieces in `lab04`). Compact checked retries (`pass@k`) fail when attempt cost exceeds checker precision or when noisy checkers approve wrong answers (`lab09`).
- **Verified local lab numbers (`lab04`, `lab09`, `lab12`, `lab13`):**
  - Training-only balance (Chinchilla): `D/N ≈ 69.9` at 10B weights ignores 20T+ serving word pieces (`lab04`).
  - Training a smaller **3B** model longer: pays extra upfront training math once so every future served word reads far fewer weights from chip memory (`lab04`).
  - Training an **8B** model on **15T** word pieces vs. **70B** at `20N`: saves **1.15×** total lifecycle math (`lab12`).
  - Repeating 1T unique word pieces for 8 passes (epochs): yields **6.59T** effective word pieces (**0.82** efficiency) (`lab04`).
  - Matrix-equalized updates vs. scalar step sizes: **0.0083** loss vs. **0.1492** loss (`lab04`). Variance-reduced matrix updates (`MARS-M`, `Muon`) are verified in `lab04` and `lab13`.
  - 4-bit stored weights (`W4A16`): raises interactive batch chip use from **21.7% to 86.7%** (`lab09`).
  - Compact checked retries (`pass@k`): cuts cost per verified success by **12.9×** (`lab09`). Under rising verifier noise, proxy pass rate drops to **60.3%** (`lab09`).

---

### Why Decoupled Practice Answers and Mid-Difficulty Filtering Stop Reasoning Chips From Waiting on Stragglers

- **Plane 3 — What is physically happening:** To improve math and code reasoning, the model writes several step-by-step answers per prompt. An automated test or math checker grades each answer as right or wrong (Reinforcement Learning with Verifiable Rewards, or `RLVR`). The update raises the odds of winning traces and lowers the odds of failing ones.
- **Why this is a problem:** Some prompts trigger very long reasoning chains while most finish fast. In lockstep training, every chip waits for the single longest trace before updating weights. In group-comparison training (`GRPO`), if every attempt fails or succeeds together, all scores tie and yield zero learning signal.
- **Why it is hard:** Reasoning length cannot be known before generation ends. Removing the lockstep wait lets older workers submit traces made by outdated weights, which can destabilize updates.
- **Why the solution works:**
  1. **Length caps and decoupled practice workers:** Cap runaway traces and decouple answer generation from weight updates. Fast workers start the next prompt right away instead of sitting idle.
  2. **Medium-difficulty prompt filtering and spare-chip leasing:** Route compute to prompts the model solves roughly half the time. Groups then contain both right and wrong answers. Lease idle serving chips only when live user queues are empty (`services/orchestrator/` + `services/router-go/`).
- **Where it breaks (disproof condition):** Large version gaps in decoupled workers make traces too stale and destabilize learning. Missing or noisy checkers turn training into reward gaming (`incentive_or_proxy_gap`).
- **Verified local lab numbers (`lab05`):**
  - Lockstep straggler wait: one heavy-tail reasoning trace forces every finished chip in the batch to sit idle while waiting for the final answer (`lab05`).
  - Capped decoupled practice workers: bound runaway trace lengths and refill fast workers immediately so step time tracks average length instead of the worst straggler (`lab05`).
  - Group-relative zero-signal collapse (`G = 8`): prompts with a **5%** pass rate (`p = 0.05`) produce **66.3%** all-tied groups (`lab05`).
  - Medium-difficulty selection (`p ≈ 0.45`): cuts zero-signal group waste from **66.3% to 1.0%** (`lab05`).

---

### Why Splitting Prompt Reading From Reply Writing Over Fast Links Ends Tail Typing Pauses

- **Plane 4 — What is physically happening:** Live serving runs two different physical jobs. Reading a new prompt (prefill) runs heavy math across thousands of word pieces in one burst. Writing a reply (decode) outputs one word piece at a time and needs steady spacing between words (inter-token latency, or `ITL`). A router directs incoming requests to chips and streams replies back.
- **Why this is a problem:** When prompt reading and word writing share one chip, a long prompt pauses every active user's reply. Separately, a single-threaded Python router locked by its single-core interpreter lock (`GIL`) cannot dispatch requests fast enough. Downstream chips then sit starved of work.
- **Why it is hard:** Splitting prompt reading and word writing across chip pools requires sending saved conversation history (`KV` cache) over the network. On slow cables, copying that history takes far longer than simply re-reading the prompt locally.
- **Why the solution works:**
  1. **Split pools over fast direct-memory links (`400G RDMA`):** Separate prompt reading and word writing when fast 400-gigabit direct-memory links ship saved history in tens of milliseconds. Automatically collapse back to shared mode whenever link speed drops.
  2. **Multi-threaded Go routing (`services/router-go/`):** Replace single-core Python routing with Go to remove the single-core lock ceiling. Route repeated prompts to chips holding matching prefixes (prefix-cache affinity). Immediately reclaim leased reasoning chips when live users arrive (atomic preemption). Carry standard request trace IDs, measure real streaming timing (first-word wait and per-word pace), and mirror test traffic without blocking live replies.
- **Where it breaks (disproof condition):** Splitting pools hurts delay on tiny prompts (under **1 ms** to read). It also breaks whenever network transfer takes longer than local reading (`kv_transfer_ms > prefill_ms`), as on 10G Ethernet.
- **Verified local lab numbers (`lab06` and `services/router-go/`):**
  - Shared-chip stall: a **320 ms** prompt burst pushes slowest 1% wait between words (`p99 ITL`) from **18.0 ms to 338.0 ms** (`lab06`).
  - Split pools over fast direct-memory links (`400G RDMA`): move saved history quickly enough to isolate live reply writing from head-of-line prompt-reading stalls (`lab06`).
  - Split pools over **10G Ethernet**: transfer takes **3,221.2 ms**, breaking the split and forcing auto-collapse (`lab06`).
  - Single-core Python router (locked by `GIL`): hits a single-core dispatch ceiling and starves downstream chips even when chip capacity sits free (`lab06`).
  - Multi-threaded Go router (`services/router-go/`): dispatches requests across all host CPU cores without an interpreter lock, removing host-side chip starvation (`lab06`). Local tests exceed **97k–100k** mock routes per second under `go test -race`.

---

### Checked Tool Loops, Layered Runtime Guards, and External Custody Stop Silent Agent Failures

#### Step-Level Checks and Log Trimming Stop Compounding Errors and Quadratic Prompt Growth

- **Plane 5A — What is physically happening:** An automated agent runs a chain of steps—reading files, calling tools, and editing outputs—to finish a job. Each turn passes prior context back into the model. Failed steps trigger retries or safety blocks.
- **Why this is a problem:** Small per-step errors multiply over long chains. At 90% per-step reliability, 20 unchecked steps succeed only **12.2%** of the time ($0.9^{20}$). Pasting full raw tool logs on every turn balloons prompt length and spend. Counting only the winning attempt hides retry and blocked-attempt cost.
- **Why it is hard:** Blindly trimming history can delete needed error messages or rules. Retrying without an objective check simply repeats guesses while burning word pieces.
- **Why the solution works:**
  1. **Test-checked retry loops and rolling summaries:** Run a deterministic test check after each step and retry only failed steps. Compact older tool logs into short structured state summaries.
  2. **Retry-inclusive shadow checks and rollback switches (`app/backend/shadow_evaluator.py`):** Count every retry and blocked attempt in total cost with Wilson 95% confidence intervals. Automatically recommend rollback when first-word wait, cost multiplier, safety block rate, or error rate crosses its budget.
- **Where it breaks (disproof condition):** On single-step jobs (`T = 1`) or tasks without an objective check, retry loops add cost without reliable error detection.
- **Verified local lab numbers (`lab07`):**
  - 20-step unchecked loop at 90% per-step reliability: **12.2%** task success and **325,000** prompt word pieces burned (`lab07`).
  - Test-checked retry loop with rolling compaction: catches bad steps before errors compound across turns and replaces raw logs with compact state summaries (`lab07`).

#### Four Independent Runtime Guards Stack Failure Probabilities While Local Logs Never Prove Custody

- **Plane 5B — What is physically happening:** Deployed models face deliberate attacks. These include trick prompts (jailbreaks), encoded text, hidden instructions inside retrieved documents (indirect `RAG` injection), and unsafe tool calls. When stored weights are released publicly (open weights), an attacker can retrain them directly. Operators also keep audit logs to prove what ran and when.
- **Why this is a problem:** Relying on built-in model refusal alone leaves wide bypass gaps. For open-weight models, a few dozen retraining steps strip away standard refusal training. For audit logs, hashes kept only in local SQLite can be altered or rolled back by anyone controlling that machine.
- **Why it is hard:** Extra safety filters and tamper-resistant weight updates can reject harmless user requests. Software running inside one server cannot by itself prove independent external custody.
- **Why the solution works:**
  1. **Four-layer runtime checks (`services/guardrails/`):** Stack separate checks for input trick prompts, encoded payloads, isolated retrieved text, and strict tool allowlists. No single bypass reaches a dangerous tool call.
  2. **Tamper-resistant weight training (`TAR`):** Train open weights so harmful retraining degrades refusal slowly instead of collapsing right away, accepting a measured drop on normal tasks.
  3. **Write-once custody contracts (`services/audit_retention/custody_adapters.py`):** Enforce create-only write-once storage (`WORM` Object-Lock), key-signed envelopes (`KMS`), and tenant-scoped identity review (`OIDC`). Keep all external durability and production gates `false` until real external owner systems are connected.
- **Where it breaks (disproof condition):** For publicly released weights, no weight-level defense gives an absolute guarantee against unlimited white-box retraining. Local self-signed logs never prove external tamper resistance.
- **Verified local lab numbers (`lab08`):**
  - Base refusal alone: **37.5%** average bypass rate across jailbreak, encoding, hidden retrieved-document instructions, and tool-misuse probes (`lab08`).
  - Four-layer runtime guardrails (`services/guardrails/`): force an attack to defeat four separate checks in series rather than a single refusal layer (`lab08`).
  - Standard open-weight refusal training (`RLHF`): drops to **3.6%** survival after **50** retraining steps (`lab08`).
  - Tamper-resistant weight training (`TAR`): preserves **64.1%** survival after **200** retraining steps, at a **10.6%** normal-task accuracy cost (`lab08`).

---

## 5-Whys Chain: Why Faster AI Chips Alone Never Fix End-to-End Cost or Safety

1. **Why 1:** Why do organizations spend far more on AI than peak chip speed sheets predict?
   *Because single-user reply writing uses only **0.3%** of chip math (`lab01`), while unchecked 20-step agent loops fail **87.8%** of runs (`lab07`).*
2. **Why 2:** Why do fast math circuits sit idle while multi-step software loops burn word pieces?
   *Chip memory wires move bytes far slower than math units multiply them, and upper software layers replay huge raw logs without checking steps.*
3. **Why 3:** Why can engineers not simply add more servers or stronger refusal prompts?
   *Cross-server layer splits stall chips behind slow inter-server cables (`lab03`). Single-layer refusal inside the same word predictor still misses multi-step and encoded attacks (`lab08`).*
4. **Why 4:** Why do isolated single-plane fixes fail to eliminate total system waste?
   *Speeding up raw word generation still wastes money when slow stragglers freeze training (`lab05`) or unchecked agent retries multiply errors (`lab07`).*
5. **Why 5 (Fundamental Limits):** Every bottleneck hits six hard walls: **`waiting_or_movement`**, **`boundary_constraint`**, **`sample_support`**, **`information`**, **`feedback_or_delay`**, and **`incentive_or_proxy_gap`**.

---

## Spec-Sheet Hype Collides With Five Hard Physical Realities Across the Stack

Full contradiction records live in `findings/CONTRADICTIONS-AND-GAPS.md` and `findings/BY-LIMIT.md`. Five recurring gaps appear across academic theory, research labs, and live production:

1. **Peak chip math speed vs. memory-wire limit:** Spec sheets headline peak dense math speed (`TFLOPS`). Single-user word writing still sits deep in the memory-bound zone (**0.3%** chip math use at `M = 1` in `lab01`).
2. **Active specialist math vs. total chip memory:** Cutting active math **10×** with selective specialists leaves all **55.9 GiB** of weights in memory. Skewed routing also creates slow-worker waits (**2.31×** in `lab02`).
3. **Training-only sizing vs. lifetime serving cost:** Training-only sizing (Chinchilla) ignores trillions of future serving word pieces. A smaller model trained longer lowers total lifetime weight-read cost (`lab04`).
4. **Split serving everywhere vs. network cable speed:** Splitting prompt reading from word writing removes head-of-line pauses over fast direct-memory links (`400G RDMA`). Slow **10G Ethernet** links make history transfer slower than local re-reading (`lab06`).
5. **Model refusal and local hashes vs. system safety and external custody:** Built-in refusal fails **37.5%** of synthetic probes (`lab08`). Local self-signed hashes never replace independent write-once storage (`WORM`), real enterprise identity (`OIDC`), and owner-reviewed held-out trials.

---

## Five Unsolved Frontier Limits Still Cap Real-World AI Systems

Across all five planes, five hard problems remain open at the research frontier:

1. **Single-user chip underuse (`Plane 1`):** Fused attention and 4-bit weights shrink traffic. Reading billions of stored numbers per word still leaves interactive serving bound by memory wires.
2. **Total memory vs. active math in sparse models (`Plane 2`):** Selective specialists cut active math per word. Yet inactive specialists still fill chip memory and stay sensitive to shifting user topics.
3. **Policy staleness and noisy checkers (`Plane 3`):** Decoupled reasoning loops recover idle chip time. However, large version gaps destabilize updates and flawed checkers reward shortcuts.
4. **Cable-speed thresholds for split serving (`Plane 4`):** Split serving requires fast direct-memory links (`400G RDMA`). Clusters on slower links stay exposed to prompt-burst stalls.
5. **White-box retraining and external custody (`Plane 5`):** Tamper-resistant training slows harmful fine-tuning at a **10.6%** accuracy tax, yet no weight-only defense survives unlimited retraining. Production safety still requires independent external custody and held-out human review.

---

## Verified Local Artifacts Pass Checks While All Production and Custody Gates Stay Closed

- **Static Course Site (`site/`):** All 8 illustrated plain-language units (`site/unit-1.html`–`unit-8.html`), `site/index.html`, and `site/sources.html` were rebuilt from `signal-desk-ui` (`cca78029`). They pass **65/65** kit quality, plain-language, visual, and accessibility (axe) tests plus **40/40** Playwright checks.
- **Live Operator Workbench (`app/frontend/` + `app/backend/`):** Surfaces **13** papers, **13** Zero-GPU labs (`lab01`–`lab13`), and **12** plain-language packets (`mml/`, `draft_awaiting_meaning_review`, `claims_allowed: false`). It also includes **36** NotebookLM files, interactive Flywheel/Tradeoff/Learning/Atlas views, and tenant-scoped review workflows.
- **Production and External Gates:** `data_rights_authorized`, `held_out_execution_authorized`, `external_durability_verified`, `anti_rollback_verified`, and `production_authorized` stay strictly `false`. They remain closed pending real external owner evidence.
