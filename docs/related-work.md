# Related work

This page links the study to papers. It says plainly which entries were read and by whom.

- **Read for this repo.** The full text was read by the assistant that wrote this page (an AI), and the summary below is from that reading.
- **Listed, not read by the author.** The author (the operator) has not read these. During the study an AI reader read each full text and wrote private notes. Those notes are not published. The entries below are fresh, short descriptions in our own words, checked only against each paper's arXiv abstract page (title, authors, date). A "what we took" line is our reading of the AI reader's notes, not a verified claim about the paper.
- **To read.** Found, title checked, nothing summarised.

All arXiv ids were fetched on 2026-12 and the title matched. Almost all of these are preprints. Do not assume peer review.

## Read for this repo

<a id="lost-in-the-middle"></a>
### Lost in the Middle: How Language Models Use Long Contexts

Nelson F. Liu, Kevin Lin, John Hewitt, Ashwin Paranjape, Michele Bevilacqua, Fabio Petroni, Percy Liang. 2023, TACL. [arXiv 2307.03172](https://arxiv.org/abs/2307.03172).

- **Method.** Two tasks with the position of the relevant information changed on purpose. In multi-document question answering the answer sits in one of 10, 20 or 30 documents. In key-value retrieval the model must return the value for one key. Models: two open ones (MPT-30B-Instruct, LongChat-13B 16K) and two closed ones (GPT-3.5-Turbo and Claude-1.3, with long-window variants).
- **Main result.** Accuracy is highest when the relevant item is at the start or the end of the input and falls when it is in the middle, a U-shaped curve. With the answer in the middle, GPT-3.5-Turbo's accuracy can fall by more than 20 points, and in the 20- and 30-document cases it ends below its score with no documents at all (56.1%). Models built for longer windows did about the same as their short-window versions when the input fit both. Putting the question before and after the documents fixed the key-value task almost completely but changed the question-answering trend little.
- **Limits.** 2023 models and question answering over retrieved text. It is not a test of coding agents or of any Claude model of today.
- **What we took.** A reason for caution about F3 and F8 in [context and compaction](findings/context-and-compaction.md): our coordinator's context grew from 77,773 to 328,133 tokens per call, and a summary lost numbers. A fact that sits in the middle of a long context is the fact most at risk, so we keep facts in files and re-read them. This paper does not measure our case. It does not show that our sessions lost facts because of position.

## Listed, not read by the author

### Harness design and context

<a id="harness-design-study"></a>
**An Empirical Study of Harness Design for Coding Agents.** Run-Ze Fan et al., 2026. [arXiv 2609.20804](https://arxiv.org/abs/2609.20804). Varies context management, planning and tool set in a small agent loop on open models, one run per setting. Context management helped a lot at a 32k window (a 35.7 point average gap) and little at 128k (2.7 points). *Took:* a window that fills is the case to avoid, so hand off instead of relying on compaction (F3, F12). *Caution:* open models, not Claude.

<a id="context-as-a-tool"></a>
**Context as a Tool: Context Management for Long-Horizon SWE-Agents.** Shukai Liu et al., 2025. [arXiv 2512.22087](https://arxiv.org/abs/2512.22087). Lets the agent decide when to compress its history, at the end of a subtask. Needs training. *Took:* the timing idea only. Write state to files, then compact or hand off at a natural boundary (F7, F8).

<a id="locoeval"></a>
**A Scalable Benchmark for Repository-Oriented Long-Horizon Conversational Context Management (LoCoEval).** Yang Liu et al., 2026. [arXiv 2603.06358](https://arxiv.org/abs/2603.06358). A synthetic benchmark of long repository-development chats. Retrieving similar past turns beat three memory systems, and longer chats scored lower. *Took:* plain files you can search are a sound design, and fine detail is lost first (F8). *Caution:* synthetic chats, no Claude models.

<a id="longhorizon-harness"></a>
**LongHorizon-Harness: Advancing Long-Horizon Agents for Real-World Tasks.** Ziyu Ma et al., 2026. [arXiv 2608.01964](https://arxiv.org/abs/2608.01964). Keeps task state outside the model's context and updates it only from checked evidence. One reported gain: 51.8% to 80.7% on one benchmark with one open model, with no ablation and 2.3 to 3.6 times the tokens on two of three benchmarks. *Took:* the per-task state file in the [design](experiment/design.md).

<a id="code-as-agent-harness"></a>
**Code as Agent Harness.** Xuying Ning et al., 2026. [arXiv 2605.18747](https://arxiv.org/abs/2605.18747). A survey, so no new measurements. Argues for memory kept outside the context with provenance, plans as saved artifacts, and checks from deterministic sensors. *Took:* plan files, "summary plus handle, not raw logs", and the stance in [guards](findings/guards.md).

<a id="context-engineering-survey"></a>
**A Survey of Context Engineering for Large Language Models.** Lingrui Mei et al., 2025. [arXiv 2507.13334](https://arxiv.org/abs/2507.13334). A broad survey of how context is built, retrieved and managed. *Took:* vocabulary (working memory, long-term memory, forgetting).

### Memory and learning from experience

<a id="reflexion"></a>
**Reflexion: Language Agents with Verbal Reinforcement Learning.** Noah Shinn et al., 2023. [arXiv 2303.11366](https://arxiv.org/abs/2303.11366). After a failed try the agent writes a short lesson in words, and the next try reads the last one to three. *Took:* the failure notes in the experiment, capped at 3 and tied to an outside check ([results](experiment/results.md)). *Caution:* tasks that reset cleanly between tries.

<a id="generative-agents"></a>
**Generative Agents: Interactive Simulacra of Human Behavior.** Joon Sung Park et al., 2023. [arXiv 2304.03442](https://arxiv.org/abs/2304.03442). Agents keep a stream of memories and retrieve by recency, importance and relevance. *Took:* rank old notes down before you delete them.

<a id="expel"></a>
**ExpeL: LLM Agents Are Experiential Learners.** Andrew Zhao et al., 2023 (AAAI-24). [arXiv 2308.10144](https://arxiv.org/abs/2308.10144). Keeps short insights with a vote count, and removes one that falls to zero. *Took:* the idea of promoting a lesson after it is confirmed again, by analogy only; no paper tests the number "twice" ([design](experiment/design.md), lessons layer).

<a id="agent-workflow-memory"></a>
**Agent Workflow Memory.** Zora Zhiruo Wang et al., 2024. [arXiv 2409.07429](https://arxiv.org/abs/2409.07429). Turns successful runs into reusable workflows. *Took:* a lesson written as "when X, do Y" transfers better than a story, and one success with an outside check can be enough.

<a id="memgpt"></a>
**MemGPT: Towards LLMs as Operating Systems.** Charles Packer et al., 2023. [arXiv 2310.08560](https://arxiv.org/abs/2310.08560). Pages data between a small main context and external storage; evicted messages stay readable. *Took:* archive, never delete (F7, `log recall`).

<a id="voyager"></a>
**Voyager: An Open-Ended Embodied Agent with Large Language Models.** Guanzhi Wang et al., 2023. [arXiv 2305.16291](https://arxiv.org/abs/2305.16291). A game agent that adds a skill to its library only after it checks the skill works. Results rest on 3 trials per cell. *Took:* promote a lesson to a skill, gate or test only after a check.

<a id="mem0"></a>
**Mem0: Building Production-Ready AI Agents with Scalable Long-Term Memory.** Prateek Chhikara et al., 2025. [arXiv 2504.19413](https://arxiv.org/abs/2504.19413). **A vendor paper**: the authors build the product. Extracts facts and checks each new one against old ones (add, update, delete, no-op). On its own benchmark, passing the full chat scored higher (72.90%) than the memory system (66.88%), and the memory system was faster. *Took:* check a new note against old ones before you add it. Memory buys speed and cost, not accuracy.

<a id="memory-survey"></a>
**A Survey on the Memory Mechanism of Large Language Model based Agents.** Zeyu Zhang et al., 2024. [arXiv 2404.13501](https://arxiv.org/abs/2404.13501). A taxonomy of memory sources, forms and operations. Few of the systems it lists forget anything (about 6 of 28). *Took:* no standard eviction rule exists, so we prefer evidence-based flags to time-based expiry.

### A web page and a blog post

- **A public agent leaderboard page** (HAL, Online Mind2Web) compares scaffolds and models by cost. Used in the [design](experiment/design.md) as a hypothesis, with the page's own caveats. Listed, not read in depth.
- **A blog post (10 August 2026)** that retells LongHorizon-Harness for another coding tool. Secondary; it drops the paper's qualifier about the model, and its author also sells a book on the tool. We use the paper, not the post. No link is given because we did not verify one.

## To read

No summary. Title, authors and date match the arXiv page.

- [RULER: What's the Real Context Size of Your Long-Context Language Models?](https://arxiv.org/abs/2404.06654) Hsieh et al., 2024. Tests long-context models beyond simple retrieval. Relevant to F3.
- [SWE-agent: Agent-Computer Interfaces Enable Automated Software Engineering](https://arxiv.org/abs/2405.15793) Yang et al., 2024. Relevant to the tool-set question.
- [Towards a Science of AI Agent Reliability](https://arxiv.org/abs/2602.16666) Rabanser et al., 2026. Our design cites the leaderboard's reliability page for the idea of recording the spread of cost across similar tasks; we have not read this paper.
