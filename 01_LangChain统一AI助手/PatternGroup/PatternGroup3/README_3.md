#### The following practice code is intended for learning purposes only. Contact: architect@ajou.ac.kr, audit@korea.ac.kr Sungryel Lim, Ph.D.

# Group3 · Retrieval Augmentation + Autonomous Action — Example Code (patterns ⑦–⑧)

This folder organizes the last group covered in the textbook, patterns ⑦–⑧, based on LangChain 1.x
as examples that actually run. The hands-on sessions are based on the `.ipynb` notebooks.
(`.py` scripts containing the same code are also included, so
you can run them as is if needed.)

> `pattern7_rag.py` / `pattern8_agent.py` / `capstone_day3_rag_agent.py` /
> `requirements.txt`

To run the Group3 comprehensive practice file, `pattern7_rag.py` /
> `pattern8_agent.py` must be in the same folder.

- `pattern7_rag.ipynb` — Pattern ⑦ RAG (Retrieval-Augmented Generation)
  Core API: `Chroma`, `OpenAIEmbeddings`, `as_retriever()`, `RunnableParallel(context, question)`
- `pattern8_agent.ipynb` — Pattern ⑧ Agent
  Core API: `create_agent`, `@tool`, `bind_tools`, `agent.invoke()`
- `capstone_rag_agent.py` — **Comprehensive practice**: an internal document search Agent that wraps the retriever of pattern ⑦
  as a Tool of pattern ⑧ (see "Connecting pattern ⑦ → ⑧" below. Because it combines other pattern
  files by directly `import`ing them, it is provided only as `.py`.)

## Version notes (as of 2026.08)

- Pattern ⑦ uses the installed `langchain-chroma` 1.x package. Documents are stored in the vector DB
  (`Chroma.from_documents`), and the `retriever` is attached with `RunnableParallel` to the existing
  LCEL chain (pattern ①) as is, so it is best understood not as a new concept but as an extension
  of pattern ①.
- Pattern ⑧ uses `from langchain.agents import create_agent` instead of
  `from langgraph.prebuilt import create_react_agent` introduced in the textbook. `create_react_agent`
  still works, but from LangGraph 1.0 a Deprecation warning saying "moved to `langchain.agents.create_agent`"
  appears. The core concepts and usage — ReAct-based Agent, `tools=[...]`, `agent.invoke()` —
  remain the same.
- Both patterns were structurally verified without real OpenAI calls.
  - Pattern ⑦: by replacing `OpenAIEmbeddings` with `DeterministicFakeEmbedding` and `ChatOpenAI` with
    `FakeListChatModel`, the entire chain — vector storage → retrieval → prompt assembly → answer — was
    run offline and confirmed. `pattern7_rag.ipynb` was also verified in the same way by
    running all 11 code cells through nbclient.
  - Pattern ⑧: `bind_tools()` (LLM reasoning for Tool selection) cannot be replaced by a Fake model,
    so with the real `ChatOpenAI` class we only confirmed that Agent creation and the `invoke()` call have correct API signatures
    and message formats. Due to the same
    limitation, `pattern8_agent.ipynb` was verified up to notebook structure (`nbformat.validate`) and code cell syntax
    (`ast.parse`) instead of full execution. The actual Tool selection results need an API key
    for final confirmation.
- Both notebooks contain the same code as `pattern7_rag.py` / `pattern8_agent.py`,
  so the explanations of the code itself (why it is needed, core concepts, practice scenarios) are the same
  in both formats.

## Connecting pattern ⑦ → ⑧: wrapping Retrieval as a Tool

The `search_docs` Tool of pattern ⑧ is an example search function with a few hard-coded internal documents,
but it is designed so that in practice it wraps the `retriever` of pattern ⑦ as is.
`capstone3_rag_agent.py` is the version that completes this idea as a
script that actually works.

```bash
python capstone3_rag_agent.py
```

The key part is as follows.

```python
from pattern7_rag import build_rag_chain

_, retriever = build_rag_chain()

@tool
def search_docs(query: str) -> str:
    """Search internal documents/regulations for content related to the query."""
    docs = retriever.invoke(query)
    return "\n---\n".join(d.page_content for d in docs) or "No relevant documents were found."
```

With this change, the Agent performs a real vector DB search whenever it judges it necessary.
`capstone3_rag_agent.py` `import`s `pattern7_rag.py` / `pattern8_agent.py` from the same
folder, so you must download the three files together, place them in the same folder, and run it.
The part where the retriever fetches real documents was verified offline with `DeterministicFakeEmbedding`,
and Agent creation (`create_agent`) and Tool connection were also confirmed
structurally. However, as with pattern ⑧, the Agent's actual Tool selection reasoning needs an API key
for final confirmation.

## Chain vs Agent decision criteria (practice 3)

- The number and order of required steps are fixed in advance → a **Chain** like patterns ①/④/⑥ is enough.
- How many steps are needed and which tools to use in what order must be **decided by the model case by case**
  → a pattern ⑧ **Agent** is needed.

`pattern8_agent.ipynb` runs "Check the Seoul weather and tell me if I need an umbrella" (weather check → conditional document
search, multiple steps) and "Just tell me the weather in Jeju" (ends with a single Tool call) side by side
to compare this difference directly. `capstone3_rag_agent.py` also runs the "remote work policy" question
(needs only document search) and the "weather + sick leave policy" question (needs two different Tools) side by side
to show the same comparison.

## Comprehensive practice: combining with Day1–2 to complete the final service

Stacking the three groups (Day1 patterns ①–③, Day2 patterns ④–⑥, Day3 patterns ⑦–⑧) in the order below
completes "a service where conversation context, retrieval, and action coexist".

1. On top of the basic chain of pattern ①, classify inquiries with pattern ②, and with pattern ③ (`RunnableWithMessageHistory`)
   keep per-session conversation context. (Day1)
2. Connect external Tools with pattern ④, add reliability with pattern ⑤ (`with_retry` / `with_fallbacks`),
   and combine multiple sub-chains with pattern ⑥ (`RunnableParallel` + conditional branching). (Day2)
3. When the `retriever` of pattern ⑦ is wrapped as a pattern ⑧ Tool and connected to the Agent, the Agent looks at the conversation context
   and decides by itself "whether a search is needed / whether another Tool is needed / how many steps are needed" —
   this is the final form. (Day3)
4. Turn on LangSmith tracing (`LANGSMITH_TRACING=true`), check in the trace which
   Tool the Agent called at each step, and refine the prompts/Tool descriptions.
