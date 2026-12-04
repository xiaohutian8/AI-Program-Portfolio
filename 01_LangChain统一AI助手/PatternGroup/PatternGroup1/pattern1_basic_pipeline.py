#### The following practice code is intended for learning purposes only. Contact: architect@ajou.ac.kr, audit@korea.ac.kr Sungryel Lim, Ph.D.

"""
Pattern ① Basic Pipeline
=========================================

Why it is needed
-----------
If you call an LLM directly, you have to write separate code every time, from writing the prompt to parsing the response.
Using the `|` (pipe) operator of LCEL (LangChain Expression Language),
you can bundle "prompt -> model -> output parser" into a single execution unit (Runnable).

Core concepts
---------
It is the most basic LCEL pattern in LangChain, which chains PromptTemplate | Model | OutputParser
with `|` into a single chain.

Core API
--------
- ChatPromptTemplate.from_template()
- `|` (connects Runnables with the pipe operator)
- StrOutputParser()
- chain.invoke() / chain.stream()

How to run
---------
    pip install -r requirements.txt
    export OPENAI_API_KEY="sk-..."      # Windows PowerShell: $env:OPENAI_API_KEY="sk-..."
    python pattern1_basic_pipeline.py

Practice scenario (FAQ chatbot skeleton)
------------------------------
1. Run the complete template as is and check the result.
2. Open the LangSmith trace and observe which prompt actually went into the model.
   (For LangSmith integration, see the "LangSmith tracing" explanation at the bottom of this file)
3. Compare the invoke/stream difference while changing the question topic.
"""

import os
from dotenv import load_dotenv

from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_openai import ChatOpenAI

# If you save it in the .env file as OPENAI_API_KEY=sk-..., it is loaded automatically.
load_dotenv()


def build_chain() -> "Runnable":
    """Chain PromptTemplate | Model | OutputParser into a single chain."""

    # 1) Prompt template: the {topic} slot is filled with the value at run time.
    prompt = ChatPromptTemplate.from_template(
        "Explain {topic} in one sentence"
    )

    # 2) Model: the low-cost, lightweight model used in the assignments/curriculum. Can be replaced with another model id if needed.
    model = ChatOpenAI(model="gpt-4o-mini", temperature=0.3)

    # 3) Output parser: extracts only the plain string from the model response (AIMessage).
    parser = StrOutputParser()

    # 4) Connect the three elements into a single execution unit with the LCEL pipe.
    chain = prompt | model | parser
    return chain


def run_invoke_demo(chain) -> None:
    """The most basic synchronous call: receive the complete response at once."""
    print("=== invoke(): receiving the complete response at once ===")
    result = chain.invoke({"topic": "LangChain"})
    print(result)
    print()


def run_stream_demo(chain) -> None:
    """Streaming call: receive tokens little by little as they are generated (needed for chatbot UX)."""
    print("=== stream(): receiving a token-by-token stream ===")
    for chunk in chain.stream({"topic": "RAG (Retrieval-Augmented Generation)"}):
        print(chunk, end="", flush=True)
    print("\n")


def run_topic_sweep(chain) -> None:
    """A mini practice comparing results while changing the question topic."""
    print("=== Comparing while changing the topic ===")
    topics = ["Vector DB", "AI Agent", "Physical AI"]
    for topic in topics:
        answer = chain.invoke({"topic": topic})
        print(f"- {topic}: {answer}")
    print()


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit(
            "OPENAI_API_KEY is not set. "
            "Create a .env file or set it with `export OPENAI_API_KEY=sk-...`, then run again."
        )

    chain = build_chain()
    run_invoke_demo(chain)
    run_stream_demo(chain)
    run_topic_sweep(chain)

    print(
        "If you want to turn on LangSmith tracing, additionally set the environment variables below before running:\n"
        '  export LANGSMITH_TRACING="true"\n'
        '  export LANGSMITH_API_KEY="ls-..."\n'
        '  export LANGSMITH_PROJECT="day1-pattern1"\n'
        "After setting them and running again, at https://smith.langchain.com you can see the prompts that actually went into the model and "
        "the response traces."
    )
