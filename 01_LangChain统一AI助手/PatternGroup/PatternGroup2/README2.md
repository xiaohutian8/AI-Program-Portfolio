#### The following practice code is intended for learning purposes only. Contact: architect@ajou.ac.kr, audit@korea.ac.kr Sungryel Lim, Ph.D.

# Group2 · Action + Reliability — Example Code (patterns ④–⑥)

This folder organizes the second group covered in the textbook, patterns ④–⑥, based on LangChain 1.x
as examples that actually run. The hands-on sessions are based on the `.ipynb` notebooks.
(`.py` scripts containing the same code are also included, so
you can run them as is if needed.)

> `pattern4_tool_binding.py` / `pattern5_reliability.py` / `pattern6_composite_chain.py` /
> `capstone2_comment_pipeline.py` / `requirements.txt`

To run the comprehensive practice file,
> `pattern4_tool_binding.py` / `pattern6_composite_chain.py` must be
> in the same folder.

- `pattern4_tool_binding.ipynb` — Pattern ④ Tool Binding
  Core API: `@tool`, `model.bind_tools([...])`, `response.tool_calls`
- `pattern5_reliability.ipynb` — Pattern ⑤ Reliability (retry & fallback)
  Core API: `with_retry(stop_after_attempt=N)`, `with_fallbacks([...])`
- `pattern6_composite_chain.ipynb` — Pattern ⑥ Composite Chain
  Core API: `RunnableParallel(...)`, `RunnableLambda(...)`
- `capstone2_comment_pipeline.py` — Comprehensive practice: combines patterns ④–⑥ into a
  comment classification & auto-reply pipeline (see "Connecting to the comprehensive practice" below. Because it combines other
  pattern files by directly `import`ing them, it is provided only as `.py`.)

## Setup

```bash
# 1) (Recommended) Activate the virtual environment — all subsequent commands run inside this environment.
source chain/bin/activate      # Windows(PowerShell): chain\Scripts\Activate.ps1

# 2) Check the API key
export OPENAI_API_KEY="sk-..."     # or save OPENAI_API_KEY=sk-... in the .env file
```

## Version notes (as of 2026.08)

- `@tool` / `bind_tools()` / `response.tool_calls` of pattern ④ are all current APIs used as is
  in the current version, with no separate migration issues.
- Patterns ⑤ and ⑥ are built so that you can verify how `with_retry` / `with_fallbacks` / `RunnableParallel`
  work offline without a real API key, by simulating failures with `RunnableLambda` (always raising `TimeoutError`, primary
  model failures, etc.) or directly measuring execution time with `time.perf_counter()`.
  Both notebooks have been verified by running all cells
  with nbclient.
- For pattern ④, Tool selection itself requires real model reasoning (`bind_tools`),
  so it cannot be reproduced with `FakeListChatModel`. This notebook was structurally verified with the real `ChatOpenAI` class
  only up to the `bind_tools()` signature and call flow; the actual Tool selection
  results need an API key for final confirmation.

## Connecting to the comprehensive practice

The Group2 comprehensive practice (comment classification & auto-reply) is an assignment that combines patterns ④–⑥,
and `capstone2_comment_pipeline.py` completes it as a single working script.
script that actually works.

```bash
python capstone2_comment_pipeline.py
```

The flow is as follows.

1. Run summary, sentiment analysis, and
   keyword extraction at the same time with `RunnableParallel` via `build_analysis_chains()` in `pattern6_composite_chain.py`.
2. Wrap the model used here with `with_retry()` /
   `with_fallbacks()` in the style of `pattern5_reliability.py`, so the service does not die even if a call fails.
3. If the sentiment is negative and the comment contains an order number, call the `get_order_status` Tool of `pattern4_tool_binding.py`
   directly and include the real delivery status in the staff alert.
   Other negative comments branch to a general escalation message, and positive/neutral comments
   to an auto-reply.
4. If you wrap the "action (Tool) + reliability (Retry/Fallback) + composition (Parallel/branching)" structure built this way
   with Day1's `RunnableWithMessageHistory`, it can be extended into a chatbot that keeps per-session conversation context,
   calls Tools, and is robust to failures.

`capstone2_comment_pipeline.py` `import`s `pattern4_tool_binding.py` /
`pattern6_composite_chain.py` from the same folder, so you must download the related files
together, place them in the same folder, and run it. The parallel analysis, retry, fallback, and Tool execution logic
that does not need Tool selection (`bind_tools`) is verified with `FakeListChatModel`
all the way through offline execution.
