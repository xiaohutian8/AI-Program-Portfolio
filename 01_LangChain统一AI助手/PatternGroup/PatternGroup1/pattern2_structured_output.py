#### The following practice code is intended for learning purposes only. Contact: architect@ajou.ac.kr, audit@korea.ac.kr Sungryel Lim, Ph.D.

"""
Pattern ② Structured Output
=========================================

Why it is needed
-----------
If the model response is free text, it is hard to integrate with downstream systems (branch handling, DB storage, etc.).
With `with_structured_output()`, you can force the model to return, instead of free text, an object in the form of
the Pydantic model (schema) we defined.

Core concepts
---------
Specify a Pydantic model with with_structured_output(),
so that the model returns a structured object (Python instance) directly.

Core API
--------
- with_structured_output()
- pydantic.BaseModel
- pydantic.Field(description=...)

How to run
---------
    pip install -r requirements.txt
    export OPENAI_API_KEY="sk-..."
    python pattern2_structured_output.py

Practice scenario (modifying the inquiry classification schema)
--------------------------------------
1. Modify the fields of InquiryClass below to match the actual inquiry types of our service.
2. Put in 3–5 real inquiry samples and check the classification results.
3. Design how to post-process cases where urgency is high.
"""

import os
import json
from dotenv import load_dotenv
from pydantic import BaseModel, Field

from langchain_openai import ChatOpenAI

load_dotenv()


class InquiryClass(BaseModel):
    """Result schema for classifying a single customer inquiry.

    Practice: feel free to extend the category candidates or fields to fit our service.
    e.g.) product_area: str, needs_refund: bool, suggested_team: str, etc.
    """

    category: str = Field(description="Inquiry type (e.g., Refund, Shipping, Login, Payment, Other)")
    urgency: str = Field(description="Urgency. One of low / medium / high")
    summary: str = Field(description="Summarize the inquiry in one sentence")


def build_structured_model():
    """Attach with_structured_output to a plain ChatOpenAI so that it always responds
    only in the InquiryClass form."""
    model = ChatOpenAI(model="gpt-4o-mini", temperature=0)
    structured_model = model.with_structured_output(InquiryClass)
    return structured_model


# 3–5 real inquiry samples (practice item 2: feel free to replace with any sentences you like)
SAMPLE_INQUIRIES = [
    "I requested a refund but there has been no response for 3 days",
    "Delivery is taking much longer than expected. When will it arrive?",
    "I keep failing to log in. Same thing even after resetting my password.",
    "I paid but the points were not credited, please check.",
    "I'm just enjoying the service, thank you!",
]


def classify_inquiries(structured_model) -> list[InquiryClass]:
    results = []
    for text in SAMPLE_INQUIRIES:
        result: InquiryClass = structured_model.invoke(text)
        results.append(result)
        print(f"[Input] {text}")
        print(f"  -> category={result.category!r}, urgency={result.urgency!r}")
        print(f"  -> summary={result.summary!r}")
        print()
    return results


def route_high_urgency(results: list[InquiryClass]) -> None:
    """Practice item 3: an example of post-processing items with urgency high (alerts/putting into a priority queue, etc.)."""
    high = [r for r in results if r.urgency == "high"]
    print(f"=== Urgent (high) items to handle: {len(high)} ===")
    for r in high:
        # In a real service, this is where Slack alerts, raising ticket priority, assigning a staff member, etc. would be performed.
        print(f"  🔺 Immediate action required: {r.summary} (category={r.category})")
        print(
            "     -> (example) send to the Slack #urgent-support channel, "
            "change the customer center ticket priority to the highest"
        )
    print()


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit(
            "OPENAI_API_KEY is not set. "
            "Create a .env file or set it with `export OPENAI_API_KEY=sk-...`, then run again."
        )

    structured_model = build_structured_model()
    results = classify_inquiries(structured_model)
    route_high_urgency(results)

    print("=== Serializing structured results to JSON (can be used directly for DB storage/API responses) ===")
    print(json.dumps([r.model_dump() for r in results], ensure_ascii=False, indent=2))
