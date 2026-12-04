#### The following practice code is intended for learning purposes only. Contact: architect@ajou.ac.kr, audit@korea.ac.kr Sungryel Lim, Ph.D.

"""
Pattern ③ Conversation Memory
=========================================

Why it is needed
-----------
By default, an LLM does not remember previous conversations, so the context breaks every time the turn changes.
With `RunnableWithMessageHistory`, the conversation history is automatically stored per session ID,
and on the next call that history is automatically injected into the prompt.

Core concepts
---------
RunnableWithMessageHistory automatically stores and injects the conversation history per session ID.

Core API
--------
- RunnableWithMessageHistory
- (History store) an object that manages session ID -> message list
- session_id (passed via config["configurable"]["session_id"])

Note (version information)
-----------------
This example is based on the installed LangChain 1.x; as the history storage object, instead of
`langchain_community.chat_message_histories.ChatMessageHistory`, commonly used in older examples, it uses
`langchain_core.chat_history.InMemoryChatMessageHistory`, which requires no separate package installation
(the behavior is the same). In addition, `RunnableWithMessageHistory` itself is an API for which the latest LangChain
shows a Deprecation warning saying "use LangGraph's built-in persistence instead".
It works fine for now and has the same pattern and name as taught in this curriculum, so it is used
as is, but when introducing it newly in production, moving to LangGraph-based memory is
recommended.

How to run
---------
    pip install -r requirements.txt
    export OPENAI_API_KEY="sk-..."
    python pattern3_conversation_memory.py

Practice scenario (independent memory test per session)
------------------------------------------
1. Call the same Chain with different session_ids and check that conversations do not mix.
2. Verify memory in the order "My name is OO" -> "What did I say my name was?".
3. Day1 comprehensive practice (FAQ chatbot): combine structured output (pattern ②) with this memory chain
   to build a skeleton that keeps per-session context while automatically classifying/logging each turn as an FAQRecord.
   (see build_structuring_chain / faq_chat below)
"""

import os
import warnings
from typing import Literal

from dotenv import load_dotenv
from pydantic import BaseModel, Field

from langchain_core._api.deprecation import LangChainDeprecationWarning
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.chat_history import InMemoryChatMessageHistory
from langchain_core.runnables.history import RunnableWithMessageHistory
from langchain_openai import ChatOpenAI

load_dotenv()

# RunnableWithMessageHistory shows a DeprecationWarning in the latest LangChain saying "use LangGraph's built-in persistence
# instead". It works fine for now and matches the curriculum
# name, so it is used as is, but only the warning is hidden so that the output does not get cluttered during practice.
warnings.filterwarnings("ignore", category=LangChainDeprecationWarning)

# Store that keeps session ID -> conversation history objects.
# For the practice, memory (dict) is enough, but in a real service it would be replaced with Redis/DB, etc.
store: dict[str, InMemoryChatMessageHistory] = {}


def get_session_history(session_id: str) -> InMemoryChatMessageHistory:
    """Get the history object for the session_id, or create a new one if it does not exist."""
    if session_id not in store:
        store[session_id] = InMemoryChatMessageHistory()
    return store[session_id]


def build_chain_with_memory():
    prompt = ChatPromptTemplate.from_messages([
        ("system", "You are a friendly assistant. Answer while remembering the previous conversation context."),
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


# Practice 3: FAQ chatbot logging combined with structured output (pattern ②)


class FAQRecord(BaseModel):
    """Schema for recording one turn of the FAQ chatbot as a structured log."""

    category: Literal["Product", "Payment", "Shipping", "Account", "Other"] = Field(
        description="Inquiry category classification"
    )
    answer_summary: str = Field(description="Summarize the chatbot's answer in one line")
    needs_human_followup: bool = Field(
        description="Whether a human agent is needed because the AI answer alone cannot resolve the issue"
    )


def build_structuring_chain():
    """A chain that structures each turn's question/answer into an FAQRecord.

    RunnableWithMessageHistory can automatically store output in the history only when it is a string or BaseMessage.
    A chain that uses with_structured_output() returns a Pydantic
    object, so connecting it to memory as is causes an error at the storage step.
    So no memory is attached to this chain; it takes as input the answer text produced by the conversation chain (chain_with_memory)
    and only performs classification independently.
    """
    structuring_model = ChatOpenAI(model="gpt-4o-mini", temperature=0).with_structured_output(
        FAQRecord
    )
    structuring_prompt = ChatPromptTemplate.from_messages(
        [
            (
                "system",
                "The following is one turn of a conversation between an FAQ chatbot and a user. "
                "Analyze this turn and organize it into a structured record.",
            ),
            ("human", "User question: {question}\nChatbot answer: {answer}"),
        ]
    )
    return structuring_prompt | structuring_model


faq_log: list[FAQRecord] = []


def faq_chat(chain_with_memory, structuring_chain, session_id: str, question: str) -> FAQRecord:
    """Answer while keeping per-session context, and also record each turn as a structured record."""
    # 1) Generate an answer that keeps the conversation context (pattern ③)
    answer_text = ask(chain_with_memory, session_id, question)

    # 2) Convert this turn into a structured FAQ record (pattern ②)
    record = structuring_chain.invoke({"question": question, "answer": answer_text})
    faq_log.append(record)
    print(f"           └ Category: {record.category} | Follow-up needed: {record.needs_human_followup}\n")
    return record


def demo_faq_chatbot(chain_with_memory, structuring_chain) -> None:
    """Practice 3: demo of an FAQ chatbot skeleton combining memory + structured logging."""
    print("=== FAQ chatbot: memory + structured logging combined ===")
    faq_chat(chain_with_memory, structuring_chain, "cust-001", "Hello, my order still shows as in transit. When will it arrive?")
    faq_chat(chain_with_memory, structuring_chain, "cust-001", "Do you remember what I just asked?")
    faq_chat(chain_with_memory, structuring_chain, "cust-001", "I keep getting a card error when paying. What should I do?")


def ask(chain_with_memory, session_id: str, text: str) -> str:
    response = chain_with_memory.invoke(
        {"input": text},
        config={"configurable": {"session_id": session_id}},
    )
    answer = response.content
    print(f"[{session_id}] User: {text}")
    print(f"[{session_id}] Model: {answer}\n")
    return answer


def demo_memory_recall(chain_with_memory) -> None:
    """Practice 2: check whether it remembers the name."""
    print("=== Checking memory within the same session ===")
    ask(chain_with_memory, "user-a", "Hi! My name is Chulsoo.")
    ask(chain_with_memory, "user-a", "What did I say my name was?")


def demo_session_isolation(chain_with_memory) -> None:
    """Practice 1: check that conversations do not mix between different session_ids."""
    print("=== Checking that different sessions are independent ===")
    ask(chain_with_memory, "user-b", "My name is Younghee.")
    # The user-a session was never told the name "Younghee" -> they must not mix.
    ask(chain_with_memory, "user-a", "Is my name Younghee, by any chance?")


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit(
            "OPENAI_API_KEY is not set. "
            "Create a .env file or set it with `export OPENAI_API_KEY=sk-...`, then run again."
        )

    chain_with_memory = build_chain_with_memory()
    demo_memory_recall(chain_with_memory)
    demo_session_isolation(chain_with_memory)

    structuring_chain = build_structuring_chain()
    demo_faq_chatbot(chain_with_memory, structuring_chain)

    print("=== Currently stored sessions ===")
    for session_id, history in store.items():
        print(f"- {session_id}: {len(history.messages)} messages stored")

    print("\n=== Accumulated FAQ logs ===")
    for i, record in enumerate(faq_log, start=1):
        print(
            f"{i}. [{record.category}] {record.answer_summary} "
            f"(Follow-up needed: {record.needs_human_followup})"
        )