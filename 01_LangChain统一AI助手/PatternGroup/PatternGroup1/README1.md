#### The following practice code is intended for learning purposes only. Contact: architect@ajou.ac.kr, audit@korea.ac.kr Sungryel Lim, Ph.D.

# Group1 · Understanding Patterns and Basic Assembly — Example Code (patterns ①–③)

This folder organizes patterns ①–③ covered in the textbook ("2. Understanding patterns and basic assembly")
as examples that actually run, based on LangChain 1.x. The hands-on sessions are
based on the `.ipynb` notebooks. (`.py` scripts containing the same code are
also included, so you can run them as is if needed.)

> `pattern1_basic_pipeline.py` / `pattern2_structured_output.py` /
> `pattern3_conversation_memory.py` / `capstone_day1_faq_bot.py` / `requirements.txt`

Group1 comprehensive practice
> To run the file (`capstone_day1_faq_bot.py`), `pattern2_structured_output.py` must be in the same folder
> in the same folder.

- `pattern1_basic_pipeline.ipynb` — Pattern ① Basic Pipeline
  Core API: `ChatPromptTemplate`, LCEL `|` chaining, `StrOutputParser`, `.invoke()` / `.stream()`
- `pattern2_structured_output.ipynb` — Pattern ② Structured Output
  Core API: `with_structured_output()`, `pydantic.BaseModel`, `Field()`
- `pattern3_conversation_memory.ipynb` — Pattern ③ Conversation Memory
  Core API: `RunnableWithMessageHistory`, `session_id`
- `capstone1_faq_bot.py` — **Comprehensive practice**: an FAQ chatbot combining patterns ①–③
  (see "Connecting to the comprehensive practice" below. Because it combines other pattern files by directly `import`ing them,
  it is provided only as `.py`.)

## Setup

```bash
# 1) (Recommended) Create and activate a virtual environment — all subsequent commands run inside this environment.
python3.11 -m venv chain
source chain/bin/activate      # Windows(PowerShell): chain\Scripts\Activate.ps1

# 2) Install packages: install the packages listed in requirements.txt + jupyter at once
pip install -r requirements.txt jupyter

# 3) Set the API key
export OPENAI_API_KEY="sk-..."     # or save OPENAI_API_KEY=sk-... in the .env file
```

`pip install -r requirements.txt jupyter` writes `-r requirements.txt` (the package list in the file)
and `jupyter` (a single package) in the same command, installing both
at once. It must be run inside the virtual environment activated in step 1
so that the packages are installed in that environment, and the `jupyter lab`/`jupyter notebook` you open afterwards also
uses the kernel of the same environment.

## Version notes (as of 2026.08)

- Import paths are aligned with the installed `langchain` 1.x / `langchain-core` 1.x.
  Instead of `langchain.memory.ChatMessageHistory`, common in older examples, it uses
  `langchain_core.chat_history.InMemoryChatMessageHistory`, which requires no extra package installation.
- `RunnableWithMessageHistory` currently works fine, but it is an API for which LangChain officially
  shows a Deprecation warning saying "migrate to LangGraph's built-in persistence".
  It is kept the same as the name taught in this curriculum, and a note is left at the top of each file.
- All three notebooks were verified by running all cells with nbclient using `FakeListChatModel`, without real OpenAI calls, to check the chain logic (LCEL chaining,
  per-session memory isolation, etc.). If you put in a real API key,
  it works as is.

## Connecting to the comprehensive practice

The textbook page "Comprehensive practice: FAQ chatbot scenario" is an assignment that combines patterns ①–③, and
`capstone1_faq_bot.py` is the version that completes it as a single working
script.

```bash
python capstone1_faq_bot.py
```

The flow is as follows.

1. Classify incoming inquiries into category/urgency/summary with `build_structured_model()` of `pattern2_structured_output.py`.
2. If urgency is high, create an escalation message immediately; other inquiries are
   answered with an FAQ response chain in the style of `pattern1_basic_pipeline.py`.
3. Wrap the entire response flow with `RunnableWithMessageHistory` of `pattern3_conversation_memory.py`
   to complete an FAQ chatbot that keeps conversation context per session (user).
4. Turn on LangSmith tracing (`LANGSMITH_TRACING=true`) and check whether the history is
   injected properly into the actual prompt, and how the classification step and response step are separated in the trace.

`capstone1_faq_bot.py` `import`s `pattern2_structured_output.py` from the same folder,
so you must download both files together, place them in the same folder, and run it.
The memory chain logic, excluding the classification step (`with_structured_output`), is verified with `FakeListChatModel`
all the way through offline execution.
