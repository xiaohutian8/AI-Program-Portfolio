#### The following practice code is intended for learning purposes only. Contact: architect@ajou.ac.kr, audit@korea.ac.kr Sungryel Lim, Ph.D.

"""
Pattern ⑥ Composite Chain
=========================================

Why it is needed
-----------
Running independent tasks such as summary, sentiment analysis, and keyword extraction sequentially is slow,
and conditional branching such as "do something different only when the sentiment is negative" is also hard to express.

Core concepts
---------
Run multiple Chains at the same time with RunnableParallel, and insert custom branching
logic with RunnableLambda.

Core API
--------
- RunnableParallel(key1=chain1, key2=chain2, ...)
- RunnableLambda(function)
- Reconnect the parallel execution results and branching logic with `|`

How to run
---------
    pip install -r requirements.txt
    export OPENAI_API_KEY="sk-..."
    python pattern6_composite_chain.py

Practice scenario (parallel analysis pipeline) — skeleton of the Day2 comprehensive practice (comment classification & auto-reply)
--------------------------------------------------------------------------------
1. Run the three summary/sentiment/keywords Chains in parallel and compare the execution time with sequential execution.
2. Implement the branching logic yourself for when the sentiment is negative.
3. Apply this structure as is to the Day2 comprehensive practice (comment classification & auto-reply).
"""

import os
import time
from dotenv import load_dotenv

from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_core.runnables import RunnableParallel, RunnableLambda
from langchain_openai import ChatOpenAI

load_dotenv()


def build_analysis_chains(model):
    """Three independent Chains that summarize / analyze the sentiment of / extract keywords from a single comment."""

    summary_chain = (
        ChatPromptTemplate.from_template("Summarize the following comment in one sentence:\n{comment}")
        | model
        | StrOutputParser()
    )

    sentiment_chain = (
        ChatPromptTemplate.from_template(
            "Answer the sentiment of the following comment with only one word among positive/neutral/negative:\n{comment}"
        )
        | model
        | StrOutputParser()
    )

    keyword_chain = (
        ChatPromptTemplate.from_template(
            "Answer with 2–3 key keywords from the following comment, separated only by commas:\n{comment}"
        )
        | model
        | StrOutputParser()
    )

    return summary_chain, sentiment_chain, keyword_chain


def build_pipeline(model):
    """The full pipeline that runs the three Chains at the same time with RunnableParallel, then branches
    (RunnableLambda) to a different follow-up Chain depending on the sentiment."""

    summary_chain, sentiment_chain, keyword_chain = build_analysis_chains(model)

    # 1) Run the three analyses at the same time (shorter latency than sequential execution)
    analyze = RunnableParallel(
        comment=lambda x: x["comment"],  # also pass the original comment through to the next step as is
        summary=summary_chain,
        sentiment=sentiment_chain,
        keywords=keyword_chain,
    )

    # 2) Escalate if negative, otherwise auto-reply
    escalate_chain = (
        ChatPromptTemplate.from_template(
            "Below is the analysis of a negative customer comment. Write the alert message to send to the staff member "
            "concisely.\nSummary: {summary}\nKeywords: {keywords}"
        )
        | model
        | StrOutputParser()
    )

    respond_chain = (
        ChatPromptTemplate.from_template(
            "Referring to the summary below, write a short and friendly auto-reply to the customer's comment.\n"
            "Summary: {summary}"
        )
        | model
        | StrOutputParser()
    )

    def route(x: dict) -> str:
        # Practice item 2: branching logic when the sentiment is negative
        if "negative" in x["sentiment"].lower():
            return escalate_chain.invoke(x)
        return respond_chain.invoke(x)

    route_step = RunnableLambda(route)

    pipeline = analyze | route_step
    return pipeline, (summary_chain, sentiment_chain, keyword_chain)


def demo_parallel_vs_sequential(model, comment: str) -> None:
    """Practice 1: compare the time taken by parallel vs. sequential execution."""
    summary_chain, sentiment_chain, keyword_chain = build_analysis_chains(model)

    print("=== Sequential execution ===")
    t0 = time.perf_counter()
    summary = summary_chain.invoke({"comment": comment})
    sentiment = sentiment_chain.invoke({"comment": comment})
    keywords = keyword_chain.invoke({"comment": comment})
    t1 = time.perf_counter()
    print(f"  summary={summary!r}\n  sentiment={sentiment!r}\n  keywords={keywords!r}")
    print(f"  Time taken: {t1 - t0:.2f}s\n")

    print("=== Parallel execution (RunnableParallel) ===")
    analyze = RunnableParallel(summary=summary_chain, sentiment=sentiment_chain, keywords=keyword_chain)
    t0 = time.perf_counter()
    result = analyze.invoke({"comment": comment})
    t1 = time.perf_counter()
    print(f"  result={result}")
    print(f"  Time taken: {t1 - t0:.2f}s (faster than sequential because the three calls go out at the same time)\n")


def demo_full_pipeline(model) -> None:
    """Skeleton of the Day2 comprehensive practice: the full flow of comment -> parallel analysis -> branching by sentiment."""
    pipeline, _ = build_pipeline(model)

    comments = [
        "Delivery was way too late and the packaging was a mess. I don't think I'll ever buy again.",
        "Much better than I expected! I'll buy again next time.",
    ]
    print("=== Full pipeline (analysis -> branching) ===")
    for c in comments:
        print(f"[Comment] {c}")
        output = pipeline.invoke({"comment": c})
        print(f"[Result] {output}\n")


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit(
            "OPENAI_API_KEY is not set. "
            "Create a .env file or set it with `export OPENAI_API_KEY=sk-...`, then run again."
        )

    model = ChatOpenAI(model="gpt-4o-mini", temperature=0)

    demo_parallel_vs_sequential(
        model, "Delivery was way too late and the packaging was a mess. I don't think I'll ever buy again."
    )
    demo_full_pipeline(model)
