# Lecture 9: Why Finite Unique Human Text Limits Filtering, Repetition, and Model-Written Data

## Why Training Runs Are Catching Up to the Entire Public Supply of Human Text

Published language models train on roughly 2.2 times more word pieces every year.
Early scaling studies found that 20 word pieces per parameter minimized loss for a fixed training budget.
However, models built for cheap serving train far past that point because a smaller model is trained once and queried billions of times.
Llama 3 8B trained at 94 times that ratio, and Qwen3 0.6B trained at 3,000 times that ratio.

That demand collides with a finite supply of text.
Total public human text is estimated near 300 trillion word pieces, and an unfiltered web crawl pool holds roughly 240 trillion pieces.
After strict filtering, public collections shrink to roughly one frontier run.
FineWeb holds 15 trillion pieces, DCLM-Baseline holds 3.8 trillion, and FineWeb-Edu holds 1.3 trillion.
Web text forms 95% of OLMo 2's pre-training mix.
Code, math, scientific papers, and Wikipedia are added deliberately because web crawls miss them or strip mathematical notation.

## Why Filtering Keeps Only One to Ten Percent of the Web and Still Disagrees on Quality

Curation pipelines run cheap filters before expensive models so the costliest stages see the fewest pages.
In DCLM, 100% of extracted pages drop to 19.9% after heuristic rules, 13.7% after duplicate removal, and 1.4% after a quality classifier.
Running a 70-billion-parameter model directly over 240 trillion pieces would require 50 times more math than training an 8-billion model on 15 trillion pieces.
Teams therefore ask a large model to score a sample — such as 460,000 pages — and distill those ratings into a cheap 110-million-parameter or fastText classifier.

Every filter step changes what the model can learn and must be tested by holding the model fixed and swapping only the data.
Extracting clean body text from raw HTML archives beats using Common Crawl's pre-stripped text files.
Simple rule lists carry hidden biases: C4's bad-words list disproportionately removed text about LGBTQ+ people and African American English.
Its terminal punctuation rule also dropped about 30% of text.

Even strong learned classifiers disagree sharply about what counts as quality.
In one web snapshot, FineWeb-Edu and DCLM overlapped on only 10% of the pages they marked high quality.
FineWeb-Edu favored education, history, and health, while dropping business, entertainment, and sports.
Combining multiple classifiers recovers a broader pool of useful documents.

Removing unsafe text produces opposite results depending on the goal.
Training solely on safe-scored documents raised attack success after benign fine-tuning from 38.8% to 43.8%.
The model failed because it never saw unsafe prompts paired with refusals.
Keeping rewritten unsafe text paired with refusals lowered attack success to 23.0%, and adding harm tags cut it to 20.0%.
By contrast, removing biothreat documents kept closed-book biothreat knowledge low through 300 million pieces of adversarial fine-tuning.
However, removing those documents cannot stop attacks when hazardous text is pasted directly into the prompt.

## Why Repeating Text, Removing Duplicates, and Filtering Trade Off Against Compute Budget

Repeating an entire clean dataset up to 4 times performs almost as well as fresh data.
Beyond 4 passes, returns fade steeply and reach zero near 40 passes.
Repeating a tiny 0.1% subset 100 times is far worse, degrading an 800-million-parameter model to match a 400-million model.

Duplicate removal cuts verbatim memorization by 10 times and eliminates test-set leakage, such as the 4.6% of C4 validation pages that had near-duplicates in training.
Exact hashing misses pages differing only by a date or banner ad, so teams use fuzzy word-sequence hashing across bands.
Yet global duplicate removal across 96 web snapshots backfired in FineWeb.
Pages crawled only once tended to be low quality, while good pages were recrawled and discarded.
Deduplicating each web snapshot separately solved that trap.

Hard filtering also stops paying off once compute budgets grow huge.
At low compute, throwing away weak pages wins because enough unique strong pages exist.
At very high compute, small filtered sets repeat too many times, allowing larger softly weighted pools to win.
Nemotron-CC sorted documents into quality buckets and kept 4 times more unique pieces than DCLM at the same benchmark score.
Higher-quality data also shifts the compute-optimal trade-off toward larger models rather than more word pieces, meaning scaling laws do not transfer across datasets.

## Why Model-Written Text Only Covers What Its Prompts or Source Pages Cover

Models generate training text in three ways: writing from seed prompts, distilling a teacher's outputs or next-piece probabilities, and rephrasing real web pages.
Prompt-generated textbooks can score high on targeted benchmarks while staying narrow elsewhere.
For example, phi-1.5 matched 5-times larger models on reasoning benchmarks but had 2.1 times higher perplexity on the Pile.
Broadly imitating a stronger chat model transfers style more than facts; factual accuracy on Natural Questions actually fell until prompts specifically targeted that domain.

Rephrasing existing web pages into clean styles or question-answer pairs inherits the web's broad coverage.
It also reached the same accuracy in 3 to 8 times fewer training pieces.
Training generation after generation solely on prior model outputs causes rare events to vanish first and narrows the distribution into model collapse.
Keeping real human text in the mix prevents that collapse.

## Why Data Mixtures and Streaming Work Stages Decide Final Capability and Cost

Models learn facts in direct proportion to how often those facts appear in training documents.
TriviaQA accuracy rises steadily with document mention count across every model size.
Teams upweight small, high-value sources like Wikipedia up to a few passes and use small proxy models to rank mixtures.
They then reserve the highest-quality mix for the final learning-rate decay phase.

At web scale, running filters, classifiers, and rephrasers over billions of documents is a throughput problem rather than a single-document latency problem.
Consider one 102-gigabyte chip running three stages: 2 seconds for language ID, 1 second for splitting, and 10 seconds for a 5-billion model.
Running 1,000 items sequentially takes 13,000 seconds.
Streaming items across balanced copies — 2 language-ID copies, 1 splitter, and 10 model copies — finishes 1,000 items in roughly 1,000 seconds.
Automated executors measure stage speeds, apply backpressure so fast stages never overflow memory, and split files into roughly 256-megabyte chunks for cheap retries.
Global duplicate removal cannot stream one document at a time and remains the hardest stage to scale.

## Five Whys Down to the Physical Limit of Finite Sample Support

1. Why do modern pre-training teams spend massive compute filtering, deduplicating, rephrasing, and reweighting web crawls instead of just training longer on one small clean dataset?
Because repeating a small dataset past roughly 4 passes yields rapidly shrinking gains and eventually buys zero improvement.

2. Why do aggressive quality filters that win on small test runs lose their edge on huge compute budgets?
Because throwing away 90% to 99% of raw text exhausts unique examples early, forcing excessive repetition while discarding useful middle-quality facts.

3. Why cannot prompt-generated synthetic textbooks or teacher imitation simply replace real human web text?
Because generated text only covers topics named in its seed prompts, and training solely on model outputs drops rare tail events across generations.

4. Why do models struggle on rare facts and narrow domains even as parameter counts grow into the hundreds of billions?
Because factual accuracy scales directly with how many distinct training documents mention a fact, and rare topics lack enough varied examples.

5. Why do soft quality bucketing, web-grounded rephrasing, multi-classifier ensembles, and per-snapshot deduplication govern frontier data pipelines?
Because every statistical learner is bounded by the finite diversity and coverage of distinct real-world examples, hitting the fundamental limit of `sample_support`.

**Fundamental Limit:** `sample_support`

## Everyday Words Mapped to Formal Engineering Names

| Everyday Phrase Used Above | Formal Engineering Name |
| :--- | :--- |
| Short word piece | Token |
| 20 word pieces per parameter training optimum | Chinchilla-optimal ratio |
| Raw HTML web archive vs. pre-stripped text | Common Crawl WARC vs. WET |
| Fuzzy word-sequence hashing across bands | MinHash + Locality-Sensitive Hashing (LSH) |
| Keeping all buckets while repeating top buckets more | Soft filtering / quality bucketing |
| Copying a stronger model's next-piece probabilities | Logit distillation |
| Loss of rare tails across synthetic generations | Model collapse |
| Pausing fast pipeline stages when downstream queues fill | Backpressure (NeMo Curator / XennaExecutor) |
| Saving top-quality data for the final decay phase | Mid-training / cooldown annealing |

## A Concrete Test That Could Disprove This Explanation

Train two identical 8-billion-parameter models on a 15-trillion-piece budget.
Feed the first a 1.3-trillion-piece hard-filtered set repeated 11.5 times, and the second a 6.3-trillion-piece softly bucketed set repeated 2.4 times.
Evaluate both on held-out broad web perplexity and rare-fact question answering.
If the 11.5-pass hard-filtered model wins on both metrics, then the `sample_support` repetition limit is disproved at this scale.
Likewise, if iterative training purely on model outputs without real human text preserves rare-tail perplexity over 9 generations, the model-collapse mechanism fails.

## Source Record and Review Boundary

- **Pinned Source:** `raw-material/auto-ingested/lecture9.txt`
- **Pinned Source SHA-256:** `a7f839d8bd465bdc580c9e3c889ab20af171a6c5086814ec60852237df604419`
- **inspection_scope:** `complete_source_read`
- **claims_allowed:** `false`
- **review_status:** `draft_awaiting_meaning_review`
- **production_authorized:** `false`
