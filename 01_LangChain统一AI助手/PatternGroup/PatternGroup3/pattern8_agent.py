#### The following practice code is intended for learning purposes only. Contact: architect@ajou.ac.kr, audit@korea.ac.kr Sungryel Lim, Ph.D.

"""
Pattern ⑧ Agent
=========================================

Why it is needed
-----------
Some tasks require deciding multiple steps by itself and cannot be solved with only a predefined sequence (Chain).
(e.g., "First check the weather, and if it rains, also find related documents" —
cases where the model must decide case by case how many steps are needed and in what order.)

Core concepts
---------
A ReAct pattern-based Agent looks at the results of Tool calls and repeatedly decides the next action
by itself.

Core API
--------
- create_react_agent (LangGraph)
- tools=[...]
- agent.invoke()
- SerpAPIWrapper (used by the get_weather Tool to fetch real Google search results)

Weather Tool change note
--------------------
get_weather was originally a lookup on a fixed fake_db, but now it fetches real Google search
results via SerpAPI. To use it, get a key from https://serpapi.com and save it in .env
as `SERPAPI_API_KEY=...`, and with `pip install langchain-community
google-search-results` additionally install SerpAPIWrapper itself (langchain-community) and the SerpAPI Python
client (google-search-results; note that its import name is different: serpapi).
Creation of SerpAPIWrapper is deferred until the Tool is actually called (at runtime)
— if the key were validated immediately just by importing the module, other scripts that
import this module, like capstone3, would be blocked even when they only want to use other Tools (search_docs, etc.)
without SERPAPI_API_KEY.

Version note
---------
`from langgraph.prebuilt import create_react_agent` introduced in the slides
still works, but it is an API for which, from LangGraph 1.0, a Deprecation warning appears saying "it moved to `langchain.agents.create_agent`,
so use that instead". This example keeps the same
concepts (ReAct-based Agent, tools=[...], agent.invoke()) as is and
uses `langchain.agents.create_agent`, the latest path that works without warnings.

How to run
---------
    pip install -r requirements.txt
    export OPENAI_API_KEY="sk-..."
    python pattern8_agent.py

Practice scenario (scenario-specific Agent)
-------------------------------------
1. Connect our service's Tool combination to the provided Agent template.
2. Trace with LangSmith how many steps the Agent takes to reach the final answer.
3. Distinguish problems solvable with a Chain from problems that need an Agent.
"""

import os
from dotenv import load_dotenv

from langchain_core.tools import tool
from langchain_community.utilities import SerpAPIWrapper
from langchain_openai import ChatOpenAI
from langchain.agents import create_agent

load_dotenv()

# SerpAPIWrapper reads and validates the SERPAPI_API_KEY environment variable when it is created. It is created lazily
# (lazy singleton) at the time get_weather is actually called, not at module
# import time.
_search_wrapper: SerpAPIWrapper | None = None


def _get_search_wrapper() -> SerpAPIWrapper:
    global _search_wrapper
    if _search_wrapper is None:
        _search_wrapper = SerpAPIWrapper()  # reads SERPAPI_API_KEY automatically.
    return _search_wrapper


@tool
def get_weather(city: str) -> str:
    """Look up the current weather by city name. (Performs a real Google search via SerpAPI.)"""
    query = f"{city} weather"
    try:
        result = _get_search_wrapper().run(query)
    except Exception as e:
        return f"An error occurred while searching '{query}': {e}"
    return f"Google search results for '{query}': {result}"


@tool
def search_docs(query: str) -> str:
    """Search internal documents/regulations for content related to the query. (Practice 1: a good slot to replace
    with a Tool that fits our service — for example, the retriever of pattern ⑦ can be connected as is.)"""
    fake_docs = {
        "umbrella": "When it rains, you can freely use the shared umbrellas kept on the 1st floor of the office.",
        "remote work": "Remote work is allowed up to 2 times a week with team leader approval.",
    }
    for key, content in fake_docs.items():
        if key in query:
            return content
    return "No relevant documents were found."


TOOLS = [get_weather, search_docs]


def build_agent():
    model = ChatOpenAI(model="gpt-4o-mini", temperature=0)
    # Just like create_react_agent, if you give it just the LLM + Tool list, it builds the ReAct loop
    # (Reason -> Act -> Observe -> ... -> final answer) for you.
    agent = create_agent(model, tools=TOOLS)
    return agent


def ask_agent(agent, question: str) -> str:
    print(f"[Question] {question}")
    result = agent.invoke({"messages": [("user", question)]})
    final_message = result["messages"][-1]
    print(f"[Final answer] {final_message.content}\n")
    return result


def show_intermediate_steps(result) -> None:
    """Practice 2: look at the message log to see how many steps the Agent took to reach the final answer.
    (If you turn on LangSmith, you can see the same content more clearly in the trace at https://smith.langchain.com.)
    """
    print("=== Full message log (Reason -> Act -> Observe loop) ===")
    for i, msg in enumerate(result["messages"]):
        role = msg.__class__.__name__
        tool_calls = getattr(msg, "tool_calls", None)
        if tool_calls:
            print(f"  {i}. [{role}] tool_calls={tool_calls}")
        else:
            content = getattr(msg, "content", "")
            print(f"  {i}. [{role}] {content!r}")
    print()


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit(
            "OPENAI_API_KEY is not set. "
            "Create a .env file or set it with `export OPENAI_API_KEY=sk-...`, then run again."
        )
    if not os.getenv("SERPAPI_API_KEY"):
        raise SystemExit(
            "SERPAPI_API_KEY is not set. For the get_weather Tool to perform a real Google search, "
            "get a key from https://serpapi.com and save it in .env "
            "as SERPAPI_API_KEY=..., then run again. "
            "(Packages are also required: pip install langchain-community google-search-results)"
        )

    agent = build_agent()

    # A question that may need two steps: weather check -> (if it rains) search umbrella-related documents
    result = ask_agent(agent, "Check the Seoul weather and tell me if I need an umbrella")
    show_intermediate_steps(result)

    # Practice 3: a simple lookup like this is enough with a Chain (pattern ①) alone — an example where an Agent is not really needed
    ask_agent(agent, "Just tell me the weather in Jeju")

    print(
        "Practice 3 discussion point: the first question, like 'weather check -> conditional document search', "
        "requires the model to decide by itself how many steps are needed, so an Agent fits. On the other hand, "
        "when a single Tool call is enough, as in the second question, pattern ④ (Tool Binding) alone "
        "is often sufficient. Classify our service's requests using this criterion."
    )
