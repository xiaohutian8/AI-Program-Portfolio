#### The following practice code is intended for learning purposes only. Contact: architect@ajou.ac.kr, audit@korea.ac.kr Sungryel Lim, Ph.D.

"""
Pattern ⑤ Reliability (retry & fallback)
=========================================

Why it is needed
-----------
External API and model calls can fail due to network errors, rate limits, and so on.
Specify the number of retries with `with_retry()`, and with `with_fallbacks()` connect
a substitute model (or substitute logic) on failure to prevent the whole service from going down.

Core concepts
---------
Specify the number of retries with with_retry(), and connect a substitute model on failure with with_fallbacks().

Core API
--------
- model.with_retry(stop_after_attempt=N)
- runnable.with_fallbacks([backup, ...])

How to run
---------
    pip install -r requirements.txt
    export OPENAI_API_KEY="sk-..."
    python pattern5_reliability.py

Practice scenario (injecting failure scenarios)
-----------------------------------
1. Intentionally put in an invalid model name to make the primary fail and check that the backup responds.
   (see demo_fallback_with_broken_model below)
2. Change the number of retries and observe the retry logs in the LangSmith trace.
3. Discuss where in our service the call points that absolutely need a fallback are.

Note
----
This file consists of two stages.
  (A) An offline demo that runs immediately without network/API key (simulating failures with RunnableLambda
      to first confirm how with_retry / with_fallbacks work)
  (B) An online demo that puts an invalid model name into the real ChatOpenAI to cause a real API failure -> confirm the fallback
      (OPENAI_API_KEY required)
"""

import os
from dotenv import load_dotenv

from langchain_core.runnables import RunnableLambda
from langchain_openai import ChatOpenAI

load_dotenv()


# ----------------------------------------------------------------------
# (A) Offline demo: see how with_retry / with_fallbacks behave without any network calls
# ----------------------------------------------------------------------

def demo_offline_retry() -> None:
    """Apply with_retry to a function that always fails and check that it retries exactly N times."""
    print("=== (A-1) with_retry(): checking the number of retries (offline) ===")

    attempt_count = {"n": 0}

    def flaky_call(_input: str) -> str:
        attempt_count["n"] += 1
        print(f"  Calling attempt #{attempt_count['n']}...")
        raise TimeoutError("simulated network timeout")

    robust = RunnableLambda(flaky_call).with_retry(stop_after_attempt=3)

    try:
        robust.invoke("hi")
    except Exception as e:
        print(f"  -> all 3 attempts failed, so the exception is finally raised: {e!r}")
    print(f"  -> total attempts: {attempt_count['n']} (matches stop_after_attempt=3)\n")


def demo_offline_fallback() -> None:
    """Check that with_fallbacks switches to the backup when the primary always fails."""
    print("=== (A-2) with_fallbacks(): checking the switch to substitute logic (offline) ===")

    def primary_call(text: str) -> str:
        raise ConnectionError("simulated primary server down")

    def backup_call(text: str) -> str:
        return f"[BACKUP response] {text}"

    primary = RunnableLambda(primary_call)
    backup = RunnableLambda(backup_call)
    safe_chain = primary.with_fallbacks([backup])

    result = safe_chain.invoke("When the primary fails, the backup responds")
    print(f"  -> final result: {result}\n")


# ----------------------------------------------------------------------
# (B) Online demo: create a real failure with the actual ChatOpenAI to check the fallback
# ----------------------------------------------------------------------

def demo_fallback_with_broken_model() -> None:
    """Practice 1: put a nonexistent model name as the primary to make it actually fail,
    and check that the backup, a normal model, responds instead."""
    print("=== (B) Verifying fallback with the real ChatOpenAI (online, API key required) ===")

    # Intentionally specify a model name that does not exist so that the primary fails.
    primary = ChatOpenAI(model="gpt-4o-mini-nonexistent-model", temperature=0).with_retry(
        stop_after_attempt=2
    )
    backup = ChatOpenAI(model="gpt-4o-mini", temperature=0)

    safe_chain = primary.with_fallbacks([backup])

    result = safe_chain.invoke("When the primary fails, the backup responds. Confirm this in one sentence.")
    print(f"  -> final response (came from backup): {result.content}\n")


if __name__ == "__main__":
    # (A) can be run right away even without an API key.
    demo_offline_retry()
    demo_offline_fallback()

    # (B) needs a real API key (1–2 real failed calls occur to induce the failure).
    if os.getenv("OPENAI_API_KEY"):
        demo_fallback_with_broken_model()
    else:
        print(
            "No OPENAI_API_KEY, so the (B) online demo is skipped. "
            "If you set the key in .env and run again, you can see the real API failure -> fallback flow."
        )

    print(
        "If you turn on LangSmith (LANGSMITH_TRACING=true), each retry is recorded as a separate span, "
        "so you can see directly in the trace on which attempt it succeeded/failed."
    )
