#### The following practice code is intended for learning purposes only. Contact: architect@ajou.ac.kr, audit@korea.ac.kr Sungryel Lim, Ph.D.

"""
Day3 comprehensive practice — Internal document search Agent (patterns ⑦+⑧ integrated)
========================================================

Goal
----
Completes the "Connecting pattern ⑦ -> ⑧" section of the README as a single working script.
Instead of the hard-coded example search function (fake_docs) of pattern ⑧, the real
vector DB retriever built in pattern ⑦ is wrapped as a Tool and connected to the Agent.

Composition
----
1. Take the retriever created by pattern ⑦ (build_rag_chain) as is.
2. Define a new search_docs Tool that wraps the retriever.
3. Connect it to the Agent (create_agent) together with the get_weather Tool of pattern ⑧. get_weather
   now performs a real Google search via SerpAPI instead of a fixed fake_db (see pattern8_agent.py).
   So this file also needs SERPAPI_API_KEY.
4. For questions that need multiple steps, such as "weather check + internal document search", confirm that the Agent
   actually calls the retriever.

How to run
---------
    pip install -r requirements.txt
    pip install langchain-community google-search-results   # SerpAPIWrapper dependency for get_weather
    export OPENAI_API_KEY="sk-..."
    export SERPAPI_API_KEY="..."        # get it from https://serpapi.com
    python capstone3_rag_agent.py

Caution
----
This file must be in the same folder as pattern7_rag.py / pattern8_agent.py to be
imported correctly.
"""

import os
from dotenv import load_dotenv

from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langchain.agents import create_agent

from pattern7_rag import build_rag_chain, COMPANY_DOCS
from pattern8_agent import get_weather

load_dotenv()


def build_search_docs_tool(retriever):
    """Wrap the retriever of pattern ⑦ into a Tool that performs a real search.
    (Replaces the hard-coded fake_docs version of pattern ⑧.)"""

    @tool
    def search_docs(query: str) -> str:
        """Search internal documents/regulations for content related to the query."""
        docs = retriever.invoke(query)
        if not docs:
            return "No relevant documents were found."
        return "\n---\n".join(d.page_content for d in docs)

    return search_docs


def build_capstone_agent():
    _, retriever = build_rag_chain()
    search_docs = build_search_docs_tool(retriever)

    model = ChatOpenAI(model="gpt-4o-mini", temperature=0)
    agent = create_agent(model, tools=[get_weather, search_docs])
    return agent


def ask_agent(agent, question: str) -> None:
    print(f"[Question] {question}")
    result = agent.invoke({"messages": [("user", question)]})
    final_message = result["messages"][-1]
    print(f"[Final answer] {final_message.content}\n")


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit(
            "OPENAI_API_KEY is not set. "
            "Create a .env file or set it with `export OPENAI_API_KEY=sk-...`, then run again."
        )
    if not os.getenv("SERPAPI_API_KEY"):
        # Since pattern8_agent.get_weather now performs a real Google search via SerpAPI,
        # this key is needed to run the second question below (weather + document search).
        raise SystemExit(
            "SERPAPI_API_KEY is not set. For the get_weather Tool to perform a real Google search, "
            "get a key from https://serpapi.com and save it in .env "
            "as SERPAPI_API_KEY=..., then run again. "
            "(Packages are also required: pip install langchain-community google-search-results)"
        )

    agent = build_capstone_agent()

    print(f"=== {len(COMPANY_DOCS)} documents to be searched are stored in the vector DB ===\n")

    # A question that can only be answered by actually searching internal documents (remote work policy)
    ask_agent(agent, "How many times a week can I work from home?")

    # A question that needs different Tools together (weather + document search)
    ask_agent(agent, "Tell me the weather in Seoul, and also how many days of sick leave I can take")

    print(
        "Note: when different Tools (weather, document search) are needed at the same time, as in the second question, "
        "you can see in the LangSmith trace how the Agent calls the two Tools in sequence "
        "by itself."
    )
