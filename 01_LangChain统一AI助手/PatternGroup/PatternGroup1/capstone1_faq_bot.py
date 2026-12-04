#### The following practice code is intended for learning purposes only. Contact: architect@ajou.ac.kr, audit@korea.ac.kr Sungryel Lim, Ph.D.

"""
Day1 comprehensive practice — FAQ chatbot (patterns ①+②+③ integrated)
================================================

Goal
----
Completes the "Comprehensive practice: FAQ chatbot scenario" from the slides/README by actually combining patterns ①–③
into a single working chatbot.

Composition
----
1. Classify incoming inquiries into category / urgency / summary with pattern ② (structured output).
2. If urgency is high, create an escalation message immediately (in a real service, this is where
   Slack alerts, raising ticket priority, etc. would be performed). Even then, the model is not called again,
   but the turn must still be recorded in the session history so that the context is not broken.
3. Other inquiries are answered with an FAQ response chain in the style of pattern ① (basic pipeline).
4. Wrap the entire response flow with pattern ③ (RunnableWithMessageHistory) to complete a chatbot
   that keeps conversation context per session (user). (Because escalation turns also remain in the history,
   even when a follow-up question comes in the same session, it can answer while remembering "that inquiry".)

How to run
---------
    pip install -r requirements.txt
    export OPENAI_API_KEY="sk-..."
    python capstone1_faq_bot.py

Caution
----
This file must be in the same folder as pattern2_structured_output.py to be
imported correctly (it uses the inquiry classification schema InquiryClass and build_structured_model
as is).
"""

import os
from dotenv import load_dotenv

from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.chat_history import InMemoryChatMessageHistory
from langchain_core.runnables.history import RunnableWithMessageHistory
from langchain_openai import ChatOpenAI

from pattern2_structured_output import InquiryClass, build_structured_model

load_dotenv()

# Per-session conversation history store (same structure as pattern ③)
store: dict[str, InMemoryChatMessageHistory] = {}


def get_session_history(session_id: str) -> InMemoryChatMessageHistory:
    if session_id not in store:
        store[session_id] = InMemoryChatMessageHistory()
    return store[session_id]


def build_faq_chain_with_memory():
    """An FAQ response chain that wraps a pattern ① (basic pipeline)-style prompt with pattern ③ (conversation memory).
    """
    prompt = ChatPromptTemplate.from_messages([
        ("system",
         "You are the FAQ agent for our service. Refer to the previous conversation context and "
         "answer kindly and concisely."),
        MessagesPlaceholder(variable_name="history"),
        ("human", "{input}"),
    ])
    model = ChatOpenAI(model="gpt-4o-mini", temperature=0.3)
    base_chain = prompt | model

    chain_with_memory = RunnableWithMessageHistory(
        base_chain,
        get_session_history,
        input_messages_key="input",
        history_messages_key="history",
    )
    return chain_with_memory


def escalate(inquiry: InquiryClass) -> str:
    """A version that extends route_high_urgency of pattern ② into chatbot response text."""
    return (
        f"[Staff review required] Your inquiry has been received as urgent (category: {inquiry.category}). "
        f"A staff member will contact you shortly. Inquiry summary: {inquiry.summary}"
    )


def handle_inquiry(session_id: str, text: str, structured_model, faq_chain_with_memory) -> str:
    """Handle one turn of the FAQ chatbot: classification -> (escalation if urgent / FAQ answer otherwise).

    [Fix] Previously, when urgency=high, faq_chain_with_memory was not used, so
    get_session_history() was never called. As a result, sessions that only received an escalation
    were never created in the store (and were missing from the "currently stored sessions" list), and even when a follow-up question
    came in the same session, the model did not remember that inquiry at all.
    Now, without calling the model again, the escalation turn is also recorded directly in the session history
    with add_user_message/add_ai_message so that the context is not broken.
    """
    inquiry: InquiryClass = structured_model.invoke(text)
    print(f"[Classification] category={inquiry.category!r}, urgency={inquiry.urgency!r}")

    history = get_session_history(session_id)

    if inquiry.urgency == "high":
        answer = escalate(inquiry)
        # Since the model is not called again, record it in the history manually.
        history.add_user_message(text)
        history.add_ai_message(answer)
    else:
        response = faq_chain_with_memory.invoke(
            {"input": text},
            config={"configurable": {"session_id": session_id}},
        )
        answer = response.content

    print(f"[{session_id}] User: {text}")
    print(f"[{session_id}] Chatbot: {answer}\n")
    return answer


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit(
            "OPENAI_API_KEY is not set. "
            "Create a .env file or set it with `export OPENAI_API_KEY=sk-...`, then run again."
        )

    structured_model = build_structured_model()
    faq_chain_with_memory = build_faq_chain_with_memory()

    print("=== Scenario 1: General inquiry (check that conversation context is kept within the session) ===")
    handle_inquiry("user-a", "Where can I track my delivery?", structured_model, faq_chain_with_memory)
    handle_inquiry("user-a", "The delivery tracking I just asked about, can I also do it in the app?", structured_model, faq_chain_with_memory)

    print("=== Scenario 2: Urgent inquiry (escalation branch + check that context is kept afterwards) ===")
    handle_inquiry("user-b", "I requested a refund but there has been no response for 3 days", structured_model, faq_chain_with_memory)
    # [Verification] Because escalation turns are also recorded in the history, for a follow-up question in the same session
    # the model must answer while remembering the refund case that was just received (this was impossible before the fix).
    handle_inquiry("user-b", "Can you summarize what I just asked about?", structured_model, faq_chain_with_memory)

    print("=== Currently stored sessions ===")
    for session_id, history in store.items():
        print(f"- {session_id}: {len(history.messages)} messages stored")

    print(
        "\nIf you turn on LangSmith tracing (LANGSMITH_TRACING=true), the classification step and the FAQ response step "
        "are each recorded as separate traces, so you can see which prompt went into which step."
    )
