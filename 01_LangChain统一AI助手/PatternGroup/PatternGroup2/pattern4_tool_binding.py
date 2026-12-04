#### The following practice code is intended for learning purposes only. Contact: architect@ajou.ac.kr, audit@korea.ac.kr Sungryel Lim, Ph.D.

"""
Pattern ④ Tool Binding
=========================================

Why it is needed
-----------
A model only generates text; it cannot call external APIs or take actions by itself.
If you expose function schemas to the model with `bind_tools()`, the model decides by itself and tells you
"which tool to call with which arguments to handle this request".
(Our code actually executes the function; the model only decides "what to call".)

Core concepts
---------
If you expose function schemas to the model with bind_tools(), the model decides by itself whether to call and with which arguments.

Core API
--------
- @tool (a decorator that turns a function into a LangChain Tool)
- model.bind_tools([...])
- response.tool_calls

How to run
---------
    pip install -r requirements.txt
    export OPENAI_API_KEY="sk-..."
    python pattern4_tool_binding.py

Practice scenario (adding a new Tool)
-----------------------------
1. Besides the provided get_weather example, define one more Tool function that fits our service.
   (get_order_status below is an example — feel free to change its contents.)
2. Observe which of the two Tools the model selects and under what conditions.
3. Also check the case where tool_calls is empty (judged that no call is needed).
"""

import os
import json
from dotenv import load_dotenv

from langchain_core.tools import tool
from langchain_openai import ChatOpenAI

load_dotenv()


@tool
def get_weather(city: str) -> str:
    """Look up the current weather by city name."""
    # In practice, this is where a weather service API, etc. would be called. In the practice, it is simulated with fixed values.
    fake_db = {"Seoul": "Sunny, 24°C", "Busan": "Cloudy, 21°C", "Jeju": "Rain, 19°C"}
    return f"The weather in {city} is {fake_db.get(city, 'no information')}"


@tool
def get_order_status(order_id: str) -> str:
    """Look up the delivery status by order number. (Practice item 1: example of a newly added Tool)"""
    fake_orders = {
        "A1001": "In transit (expected to arrive tomorrow)",
        "A1002": "Delivered",
    }
    return f"Order {order_id} status: {fake_orders.get(order_id, 'order number not found')}"


TOOLS = [get_weather, get_order_status]


def build_model_with_tools():
    model = ChatOpenAI(model="gpt-4o-mini", temperature=0)
    return model.bind_tools(TOOLS)


def show_tool_calls(model_with_tools, text: str) -> None:
    """Give the model a natural-language request and check which Tool it decided to call with which arguments."""
    print(f"[Request] {text}")
    res = model_with_tools.invoke(text)

    if not res.tool_calls:
        # Practice item 3: the case where the model judged that no Tool call is needed
        print("  -> no tool_calls (the model judged that no Tool call is needed)")
        print(f"  -> answered directly instead: {res.content!r}")
    else:
        for call in res.tool_calls:
            print(f"  -> selected Tool: {call['name']}, arguments: {call['args']}")
    print()


def execute_tool_calls(model_with_tools, text: str) -> None:
    """The full flow of actually reading tool_calls and executing the corresponding functions to produce the final result."""
    print(f"[Request] {text}")
    res = model_with_tools.invoke(text)

    name_to_tool = {t.name: t for t in TOOLS}
    for call in res.tool_calls:
        tool_fn = name_to_tool[call["name"]]
        result = tool_fn.invoke(call["args"])
        print(f"  -> {call['name']}({call['args']}) execution result: {result}")
    print()


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit(
            "OPENAI_API_KEY is not set. "
            "Create a .env file or set it with `export OPENAI_API_KEY=sk-...`, then run again."
        )

    model_with_tools = build_model_with_tools()

    print("=== Observing which Tool the model selects (Practice 2) ===")
    show_tool_calls(model_with_tools, "Tell me the weather in Seoul")
    show_tool_calls(model_with_tools, "Tell me the delivery status of order A1001")

    print("=== Cases where no Tool call is needed (Practice 3) ===")
    show_tool_calls(model_with_tools, "Thanks, have a great day today!")

    print("=== Chaining Tool call results through to actual execution ===")
    execute_tool_calls(model_with_tools, "Tell me both the weather in Busan and the delivery status of A1002")

    print(
        "Note: as in the second example, a single request can contain multiple Tool calls at once "
        "(which is why res.tool_calls is a list). If you add a new @tool function to model.bind_tools([...]), "
        "you can immediately extend it with a third tool."
    )
