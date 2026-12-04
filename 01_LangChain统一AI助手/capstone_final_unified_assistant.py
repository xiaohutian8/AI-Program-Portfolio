#### The following practice code is intended for learning purposes only. Contact: architect@ajou.ac.kr, audit@korea.ac.kr Sungryel Lim, Ph.D.

"""
Final comprehensive practice — Unified in-house AI assistant (full integration of patterns ①–⑧)
====================================================================

Goal
----
The three capstones so far each integrated only one pattern group.

  - capstone1_faq_bot.py        : patterns ①+②+③ (FAQ chatbot)
  - capstone2_comment_pipeline.py: patterns ④+⑤+⑥ (comment classification & auto-reply)
  - capstone3_rag_agent.py      : patterns ⑦+⑧ (internal document search Agent)

This file does not re-implement the three capstones above; it imports their core functions as is
and integrates them by "wrapping each of the three domains as a Tool and binding them to a single Agent". When a user
message comes in, the Agent (pattern ⑧) judges the nature of that message by itself and
chooses and calls the necessary Tool among FAQ answer / comment analysis & escalation / internal document search / weather lookup
on its own.

Composition (reuse map)
-------------------
1. answer_faq_question   Tool -> reuses pattern2 (InquiryClass, classification) + capstone1 (escalate)
2. analyze_and_route_comment Tool -> reuses capstone2.build_pipeline() as is
   (internally already contains patterns ④+⑤+⑥: parallel analysis + regex/Tool order lookup + reliability)
3. search_company_docs Tool -> reuses capstone3.build_search_docs_tool() + pattern7.build_rag_chain()
4. get_weather Tool        -> reuses pattern8.get_weather as is (real Google search via SerpAPI)
5. Connect the 4 Tools above to a single Agent (langchain.agents.create_agent).

What changed in how memory is handled (important)
--------------------------------------
capstone1/pattern3 implemented session memory with `RunnableWithMessageHistory`, which, as
mentioned repeatedly since the pattern3 notebook, is a Deprecated API for which LangChain advises "use LangGraph's built-in persistence
instead". This final capstone actually follows that advice:
it uses LangGraph's checkpointer directly with `create_agent(..., checkpointer=InMemorySaver())`,
and keeps per-session (per-user) conversation context with `agent.invoke(..., config={"configurable": {"thread_id": session_id}})`.
In other words, in this file "pattern ③ conversation memory" is
implemented with a LangGraph checkpointer, not RunnableWithMessageHistory.

Why pattern ⑤ (reliability) cannot be applied as is to the top-level Agent model (important, actually verified)
--------------------------------------------------------------------------------------
If you pass `build_reliable_model()` (bind_tools -> with_retry -> with_fallbacks), used in capstone2,
directly to `create_agent(model=..., tools=[...])`, the error below occurs at run time.

    AttributeError: 'RunnableRetry' object has no attribute 'bind_tools'

Internally, `create_agent` calls **by itself**
`model.bind_tools(final_tools, ...)` on the model it received, re-binding the 4 Tools we passed
(`_get_bound_model` in langchain/agents/factory.py). However, objects wrapped with `with_retry()`/
`with_fallbacks()` (`RunnableRetry`/`RunnableWithFallbacks`) are not real
ChatModels, so they have no `bind_tools` method at all. In other words, the rule "Tool Binding must be applied before
wrapping the model" is applied later by the framework on the Agent side, not by us,
so there is no way to get the order right in the first place (we actually reproduced the AttributeError above
to confirm this).

So this file applies it in two layers.
  - For "leaf" models (the FAQ classifier and the models used for comment analysis/lookup), as before,
    retry + fallback is applied as is with build_reliable_model() — these are not passed directly to create_agent
    but are only used inside each Tool function, so there is no problem.
  - For the top-level Agent's model, only retry is applied via the `ChatOpenAI(..., max_retries=2)` constructor argument
    (this is still a real ChatModel, so bind_tools remains available). If you also want fallback,
    you would need to wrap the model call itself with a LangChain middleware hook, which goes beyond the scope of patterns ①–⑧,
    so it is not covered in this capstone.

How to run
---------
    pip install -r requirements.txt
    export OPENAI_API_KEY="sk-..."
    export SERPAPI_API_KEY="..."          # for the get_weather Tool (https://serpapi.com)
    python capstone_final_unified_assistant.py

Folder structure / caution
----------------
This file assumes a subfolder structure per pattern group. In the same location as this file
there are PatternGroup1/2/3 folders, and you just move the files created so far into them as is (without
changing their contents at all).

    capstone_final_unified_assistant.py
    PatternGroup1/  capstone1_faq_bot.py, pattern1_basic_pipeline.py,
                    pattern2_structured_output.py, pattern3_conversation_memory.py, ...
    PatternGroup2/  capstone2_comment_pipeline.py, pattern4_tool_binding.py,
                    pattern5_reliability.py, pattern6_composite_chain.py, ...
    PatternGroup3/  capstone3_rag_agent.py, pattern7_rag.py, pattern8_agent.py, ...

Files inside the PatternGroup folders, such as `pattern2_structured_output.py`, only import files located
in the same folder (e.g., capstone2_comment_pipeline.py importing
pattern4_tool_binding.py works as is because both are in PatternGroup2).
The problem is that this top-level file must import modules spread across three folders
at once, and by default Python only looks in the script's own folder and cannot automatically find modules
in subfolders. So below, PatternGroup1/2/3 are
added directly to `sys.path` — this is the entirety of the "newly needed
part" caused by the folder restructuring, and not a single line of the existing files inside PatternGroup is modified.
"""

import os
import sys
from pathlib import Path

# Add PatternGroup1/2/3 to the import path. The only part newly needed
# due to the folder restructuring — the existing pattern*.py / capstone*.py files inside PatternGroup
# are not touched at all.
_BASE_DIR = Path(__file__).resolve().parent
for _group in ("PatternGroup1", "PatternGroup2", "PatternGroup3"):
    for _group_dir in (_BASE_DIR / _group, _BASE_DIR / "PatternGroup" / _group):
        if _group_dir.is_dir() and str(_group_dir) not in sys.path:
            sys.path.insert(0, str(_group_dir))

from dotenv import load_dotenv
from langchain_core.tools import tool
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_openai import ChatOpenAI
from langchain.agents import create_agent
from langgraph.checkpoint.memory import InMemorySaver

from pattern2_structured_output import InquiryClass  # PatternGroup1
from pattern4_tool_binding import get_order_status  # PatternGroup2
from pattern7_rag import build_rag_chain  # PatternGroup3
from pattern8_agent import get_weather  # PatternGroup3
from capstone1_faq_bot import escalate  # PatternGroup1
from capstone2_comment_pipeline import build_reliable_model, build_pipeline  # PatternGroup2
from capstone3_rag_agent import build_search_docs_tool  # PatternGroup3

load_dotenv()


# 1) FAQ Tool: reuses pattern2 (classification) + capstone1 (escalate)
def build_faq_tool():
    # Since it is a leaf model, capstone2's build_reliable_model can be reused as is
    # (a parameter was added on the capstone2 side so it also supports structured_output).
    classifier = build_reliable_model(structured_output=InquiryClass)

    answer_chain = (
        ChatPromptTemplate.from_messages(
            [
                ("system", "You are the FAQ agent for our service. Answer concisely and kindly."),
                ("human", "{input}"),
            ]
        )
        | build_reliable_model()
        | StrOutputParser()
    )

    @tool
    def answer_faq_question(question: str) -> str:
        """Use this when the user directly asks how to use the service, etc. (e.g., 'Where can I
        track my delivery?'). The inquiry is classified first; if it is urgent (urgency=high), a staff
        escalation message is generated, otherwise an answer is generated right away."""
        inquiry: InquiryClass = classifier.invoke(question)
        if inquiry.urgency == "high":
            return escalate(inquiry)
        return answer_chain.invoke({"input": question})

    return answer_faq_question


# 2) Comment analysis Tool: reuses capstone2.build_pipeline() as is
def build_comment_tool():
    model = build_reliable_model()
    order_lookup_model = build_reliable_model(tools=[get_order_status])
    pipeline = build_pipeline(model, order_lookup_model)

    @tool
    def analyze_and_route_comment(comment: str) -> str:
        """Use this when the user passes along a review/complaint/feedback-type comment or asks for it to be analyzed.
        After running summary, sentiment analysis, and keyword extraction in parallel, it generates a staff alert (including
        order delivery status if needed) if negative, or an auto-reply message otherwise."""
        return pipeline.invoke({"comment": comment})

    return analyze_and_route_comment


# 3) Document search Tool: reuses pattern7 (retriever) + capstone3 (Tool wrapping)
def build_docs_tool():
    _, retriever = build_rag_chain()
    return build_search_docs_tool(retriever)


# 4) Assemble the top-level Agent
def build_unified_agent():
    faq_tool = build_faq_tool()
    comment_tool = build_comment_tool()
    docs_tool = build_docs_tool()
    # get_weather is already implemented in pattern8_agent.py with a real Google search via SerpAPI,
    # so it is imported and used as is.

    # Top-level Agent model: because create_agent applies bind_tools internally by itself,
    # it must not be wrapped with with_retry()/with_fallbacks() (see the docstring above). Retry is
    # applied only via max_retries in the ChatOpenAI constructor.
    agent_model = ChatOpenAI(model="gpt-4o-mini", temperature=0, max_retries=2)

    system_prompt = (
        "You are the company's unified AI assistant. Choose the appropriate tool based on the criteria below and answer.\n"
        "- If the user directly asks how to use the service, etc., use answer_faq_question.\n"
        "- If the user passes along a review/complaint/feedback-type comment, use analyze_and_route_comment.\n"
        "- If internal rules/policies need to be checked, use search_docs.\n"
        "- If weather information is needed, use get_weather.\n"
        "- Several tools may be needed at once. Call all the necessary tools, then "
        "summarize and give the final answer."
    )

    agent = create_agent(
        agent_model,
        tools=[faq_tool, comment_tool, docs_tool, get_weather],
        system_prompt=system_prompt,
        # Pattern ③: uses LangGraph's built-in persistence instead of RunnableWithMessageHistory.
        checkpointer=InMemorySaver(),
    )
    return agent


def ask(agent, session_id: str, question: str) -> str:
    """The LangGraph checkpointer automatically keeps the conversation context per session (user) thread_id."""
    result = agent.invoke(
        {"messages": [("user", question)]},
        config={"configurable": {"thread_id": session_id}},
    )
    answer = result["messages"][-1].content
    print(f"[{session_id}] User: {question}")
    print(f"[{session_id}] Assistant: {answer}\n")
    return answer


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

    agent = build_unified_agent()

    print("=== Scenario 1: FAQ question (answer_faq_question Tool expected) ===")
    ask(agent, "user-a", "Where can I track my delivery?")

    print("=== Scenario 2: Check context is kept within the same session (LangGraph checkpointer) ===")
    ask(agent, "user-a", "The delivery tracking I just asked about, can I also do it in the app?")

    print("=== Scenario 3: Negative comment + order number (analyze_and_route_comment Tool expected) ===")
    ask(agent, "user-b", "Delivery was way too late and the packaging was a mess. My order number is A1001.")

    print("=== Scenario 4: Internal document search (search_docs Tool expected) ===")
    ask(agent, "user-c", "How many times a week can I work from home?")

    print("=== Scenario 5: Check that different sessions do not mix memory ===")
    ask(agent, "user-a", "What did I just ask?")  # user-a session, so it should remember the delivery tracking question

    print(
        "Note: which of the 4 Tools (answer_faq_question, "
        "analyze_and_route_comment, search_docs, get_weather) the Agent called and how many times for each question "
        "can be seen at a glance in the LangSmith trace (LANGSMITH_TRACING=true). "
        "It is the best place to see how patterns ①–⑧ all fit together in a single flow."
    )
