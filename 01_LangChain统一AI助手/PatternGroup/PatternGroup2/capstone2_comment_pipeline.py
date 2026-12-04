#### The following practice code is intended for learning purposes only. Contact: architect@ajou.ac.kr, audit@korea.ac.kr Sungryel Lim, Ph.D.

"""
Day2 comprehensive practice — Comment classification & auto-reply pipeline (patterns ④+⑤+⑥ integrated)
====================================================================

Goal
----
Completes the "Day2 comprehensive practice: comment classification & auto-reply" in the README by actually combining patterns ④–⑥
into a single working pipeline.

Composition
----
1. Run summary / sentiment analysis / keyword extraction at the same time with pattern ⑥ (RunnableParallel).
2. With pattern ⑤ (with_retry / with_fallbacks), wrap the model calls used for analysis and replies so that
   the service does not die even if they fail (if it still fails after retries, switch to the backup model).
3. If the sentiment is negative, try to look up the order number. First, a regex deterministically
   scans the comment (fast, no API call), and only when the regex cannot find it does it move on to pattern ④ (Tool Binding)
   — the model with bind_tools(get_order_status) is only told "if there is an expression that can be seen as an order number,
   call it", and whether to actually call it and argument extraction are left to the model's
   own judgment. The arguments proposed by the model are also re-validated with the same
   regex before the real Tool is executed, filtering out order numbers the model made up (hallucination).
4. Other negative comments go to a general escalation message, and positive/neutral comments
   to an auto-reply.

How to run
---------
    pip install -r requirements.txt
    export OPENAI_API_KEY="sk-..."
    python capstone2_comment_pipeline.py

Caution
----
This file must be in the same folder as pattern4_tool_binding.py / pattern6_composite_chain.py
to be imported correctly.

[Revision history]
v1: get_order_status was only imported; in practice, the order number was parsed from the comment directly with a regex
    and the Tool function was called straight from code. The core of pattern ④ — "the model decides by itself whether to call a Tool and
    with which arguments" — was not used at all.
v2: exposed the Tool to the model with bind_tools() and read response.tool_calls so that whether to call
    and with which arguments were decided entirely by the model. However, using only this approach, even a standardized
    expression ("A1001") required an LLM call every time, which is slow, and the risk of the model making up arguments (hallucination)
    remained.
v3 (current): keeps the regex as the first-stage filter, and only unstructured expressions the regex could not find are supplemented
    with pattern ④. In addition, arguments proposed by the model are re-validated with the regex before actual execution.
    It takes both determinism & speed (regex) and flexibility (LLM), and is a structure where each covers the other's weakness (the regex's low
    recall / the LLM's potential for hallucination).
"""

import os
import re
from dotenv import load_dotenv

from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_core.runnables import RunnableParallel, RunnableLambda
from langchain_openai import ChatOpenAI

from pattern4_tool_binding import get_order_status
from pattern6_composite_chain import build_analysis_chains

load_dotenv()

# Pattern for finding standardized order numbers like "A1001" inside a comment.
# Caution: Python regex \b treats Korean (Hangul) characters as "word characters" under Unicode,
# so when Korean text is attached right after the number with no space (e.g., "A1001" followed directly by a Korean particle), \d{4}\b does not match.
# So instead of \b, lookarounds that explicitly specify the surrounding context are used. This pattern is used in two
# places: (1) the first-stage regex search in extract_order_id(), (2) format
# validation (fullmatch) of arguments proposed by the model — at string boundaries the lookaround conditions are always satisfied, so it can be used as is.
ORDER_ID_PATTERN = re.compile(r"(?<![A-Za-z0-9])[A-Z]\d{4}(?!\d)")


def extract_order_id(comment: str) -> str | None:
    """Deterministically find the order number in the comment with a regex (first stage, no API call)."""
    match = ORDER_ID_PATTERN.search(comment)
    return match.group(0) if match else None


def build_reliable_model(tools: list | None = None, structured_output=None):
    """Pattern ⑤: a reliable model that falls back to the backup model if it still fails after retries.
    (In a real service, it is common to put a model from a different family/region in the backup slot.)

    If tools are passed, pattern ④ (Tool Binding) is also applied; if structured_output (a Pydantic model) is
    passed, pattern ② (structured output) is also applied. bind_tools()/with_structured_output()
    must be applied before with_retry()/with_fallbacks() — these two methods are ChatModel-
    only, and the RunnableRetry returned by with_retry() and the
    RunnableWithFallbacks returned by with_fallbacks() do not have them, so changing the order causes an AttributeError. Passing tools and
    structured_output at the same time is not supported (they serve different purposes).
    """
    primary = ChatOpenAI(model="gpt-4o-mini", temperature=0)
    backup = ChatOpenAI(model="gpt-4o-mini", temperature=0)

    if tools:
        primary = primary.bind_tools(tools)
        backup = backup.bind_tools(tools)
    if structured_output is not None:
        primary = primary.with_structured_output(structured_output)
        backup = backup.with_structured_output(structured_output)

    primary = primary.with_retry(stop_after_attempt=2)
    return primary.with_fallbacks([backup])


def lookup_order_status(order_lookup_model, comment: str) -> str:
    """Order number lookup: supplements in the order regex (deterministic) -> pattern ④ Tool Binding (flexible) only when the regex fails,
    and the arguments produced by the model are validated again with the regex before execution.

    1) First try quickly and deterministically with the regex. If it is in the standard format ("A1001"), it finishes
       right away without an API call.
    2) Only when the regex cannot find it, delegate to the Tool-bound model — this is to supplement unstructured expressions
       that rules cannot catch, such as "A-one-zero-zero-one" (same flow as
       show_tool_calls/execute_tool_calls in pattern4.py: model.invoke() ->
       check response.tool_calls -> execute the real function).
    3) The arguments proposed by the model are always re-validated for format with the same regex, and only then is the real
       get_order_status called. If the format does not match, the value is treated as made up by the model (hallucination) and
       discarded.
    """
    order_id = extract_order_id(comment)
    if order_id:
        return get_order_status.invoke({"order_id": order_id})

    instruction = (
        "The following is a comment left by a customer. If the comment contains an expression that can be seen as an order number (1 uppercase English letter + 4 digits, "
        "e.g., A1001), call the get_order_status tool with that order number. "
        "If there is none, do not call any tool.\n\n"
        f"Comment: {comment}"
    )
    response = order_lookup_model.invoke(instruction)

    if not response.tool_calls:
        return "Could not find an order number in the comment (both regex and model failed)"

    call = response.tool_calls[0]
    if call["name"] != get_order_status.name:
        return f"Could not find an order number in the comment (a different Tool was selected: {call['name']})"

    candidate_id = call["args"].get("order_id", "")
    if not ORDER_ID_PATTERN.fullmatch(candidate_id):
        return (
            f"Could not find an order number in the comment "
            f"(the value {candidate_id!r} proposed by the model does not match the format, so it was ignored)"
        )

    return get_order_status.invoke({"order_id": candidate_id})


def build_pipeline(model, order_lookup_model):
    """On top of the parallel analysis + branching structure of pattern ⑥, add logic that looks up the delivery status at the escalation step
    with "regex first + pattern ④ Tool Binding as a supplement".

    model: general model used for summary/sentiment analysis/keyword extraction/final reply text generation (no Tools).
    order_lookup_model: a model dedicated to Tool-call decisions, with get_order_status bound via bind_tools, called only
        when the regex cannot find the order number.
    """
    summary_chain, sentiment_chain, keyword_chain = build_analysis_chains(model)

    analyze = RunnableParallel(
        comment=lambda x: x["comment"],
        summary=summary_chain,
        sentiment=sentiment_chain,
        keywords=keyword_chain,
    )

    escalate_chain = (
        ChatPromptTemplate.from_template(
            "Below is the analysis of a negative customer comment. Write the alert message to send to the staff member "
            "concisely. If there is delivery status information, include it too.\n"
            "Summary: {summary}\nKeywords: {keywords}\nDelivery status: {order_status}"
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
        if "negative" not in x["sentiment"].lower():
            return respond_chain.invoke(x)

        # If negative, first look for the order number with the regex, and only when it is not found, delegate to the Tool-bound
        # model (pattern ④). Values proposed by the model are also re-validated before execution.
        order_status = lookup_order_status(order_lookup_model, x["comment"])

        return escalate_chain.invoke({**x, "order_status": order_status})

    route_step = RunnableLambda(route)

    pipeline = analyze | route_step
    return pipeline


def demo_full_pipeline(pipeline) -> None:
    comments = [
        "Delivery was way too late and the packaging was a mess. I don't think I'll ever buy again. My order number is A1001.",
        "Much better than I expected! I'll buy again next time.",
        "Why is this taking so long to arrive, I'm really angry.",
        # An unstructured notation the regex ("A1002" without a space) cannot catch -> for checking the pattern ④ supplement path
        "I'd like to ask about a refund, I think the order number was A 1002. It still hasn't been delivered.",
    ]
    print("=== Day2 comprehensive practice: comment -> parallel analysis -> (regex/Tool lookup) -> branched reply ===")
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

    model = build_reliable_model()
    order_lookup_model = build_reliable_model(tools=[get_order_status])
    pipeline = build_pipeline(model, order_lookup_model)
    demo_full_pipeline(pipeline)

    print(
        "If you turn on LangSmith (LANGSMITH_TRACING=true), the whole flow — 3 parallel analyses + regex/Tool lookup + "
        "final reply — is recorded as a single trace tree, so you can also see how cases resolved by the regex "
        "differ in the trace from cases where the model was also called."
    )
