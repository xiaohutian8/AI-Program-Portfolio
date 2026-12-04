#### The following practice code is intended for learning purposes only. Contact: architect@ajou.ac.kr, audit@korea.ac.kr Sungryel Lim, Ph.D.

"""
====================================================================

Gradio demo - Unified in-house AI assistant (capstone_final_unified_assistant.py)
====================================================================

Why build a separate Gradio version
-----------------------------
The existing Knowledge Center demo version was meant to show a "real web service" structure
with separated backend/frontend, but that also brings in side topics such as folder structure, static file
serving, and CORS, which raise the difficulty of a short hands-on session and
may go beyond the course scope, so it is kept only as a reference demo.

Instead, this file is a lightweight demo version that starts with a single line: `python app_gradio.py`.
The logic that builds the Agent is not rewritten; it reuses
`build_unified_agent()` from `capstone_final_unified_assistant.py` as is. In other words, it simply attaches
a different face (UI) to the same brain (Agent). (Gradio itself is a library already used in the FreeStyle (Multimodal, RAG, etc.) practice
notebooks, so the learning burden is small.)

The UI layout follows the design of the reference demo (Knowledge Center) version.
  - The 4 categories (FAQ questions / comment & feedback analysis / internal document search / external information search) are
    each separated into their own tab.
  - Each category (tab) has its own independent session (LangGraph thread_id) — a conversation held in one tab
    does not mix with the conversation context of another tab. This is the same design as managing a separate
    session_id per category in the reference demo.
  - Categories are only a UX distinction; which Tool is actually used is decided by the Agent itself for
    each message. That is why, below each answer, the names of the Tools actually called are shown, playing the same
    role as the "grounding badge" in index.html.

How to run
---------
    pip install -r requirements.txt
    export OPENAI_API_KEY="sk-..."
    export SERPAPI_API_KEY="..."          # for the get_weather Tool (https://serpapi.com)
    python app_gradio.py
    # Open the http://127.0.0.1:port address printed in the console in your browser.

How to stop / reusing the port
------------------------
Pressing Ctrl+C in the terminal shuts down cleanly, and the next run can immediately reuse the same port (default 7860).
If you simply closed the terminal window or force-killed it, the previous process
may still be holding the port, but even in that case this script does not crash -
if GRADIO_SERVER_PORT is not specified and 7860 is taken, it automatically looks for a free port in the order 7861,
7862, ... and starts there (the actual port found is printed to the console
as is). If you want to pin it to a specific port (e.g., because of firewall settings),
you can specify it directly like `GRADIO_SERVER_PORT=7860 python app_gradio.py`; in this
case, if that port is taken, it reports an error as before.

Sharing with participants on the same internal network (optional)
--------------------------------------------------
By default it is accessible only from your own computer (127.0.0.1). To let participants on the same internal network
access it, just run it as is without extra settings — below,
`server_name="0.0.0.0"` already opens it on all network interfaces, and at startup
the console also prints the access address (the serving PC's LAN IP) to share with participants.

Two things to watch out for:
  1. Cost/speed - every connected participant shares the instructor's single OPENAI_API_KEY (same for SERPAPI_API_KEY).
     Before sharing, it is recommended to set a usage limit in the OpenAI dashboard.
  2. Access control - by default, anyone who knows the URL can connect without a password. If you fill in
     GRADIO_AUTH_USER / GRADIO_AUTH_PASS in `.env`, a simple shared password is applied so that everyone logs in
     with the same account. (This is minimal protection at a shared level, not separate accounts per participant).

Folder structure
---------
Place this file in the same location as capstone_final_unified_assistant.py (same
assumption as app.py: the PatternGroup1/2/3 folders must be in the same folder).

    app_gradio.py
    app.py                          (FastAPI version, left as is)
    capstone_final_unified_assistant.py
    static/index.html               (for the FastAPI version, left as is)
    PatternGroup1/  PatternGroup2/  PatternGroup3/
"""

import os
import socket
import uuid

# Must be set before importing Gradio. On an internal/restricted network, if telemetry calls
# are blocked, startup can become unnecessarily slow or leave warnings, so it is turned off by default.
os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")

from dotenv import load_dotenv
import gradio as gr

from capstone_final_unified_assistant import build_unified_agent

load_dotenv()


def _check_required_env() -> None:
    missing = [k for k in ("OPENAI_API_KEY", "SERPAPI_API_KEY") if not os.getenv(k)]
    if missing:
        raise SystemExit(
            f"{', '.join(missing)} is not set. "
            "Create a .env file or set it as an environment variable, then run again."
        )


def _get_classroom_auth() -> tuple[str, str] | None:
    """If both GRADIO_AUTH_USER/GRADIO_AUTH_PASS in .env are filled in, enable the shared login;
    otherwise run without authentication (None)."""
    user = os.getenv("GRADIO_AUTH_USER")
    password = os.getenv("GRADIO_AUTH_PASS")
    if user and password:
        return (user, password)
    return None


def _get_lan_ip() -> str:
    """Estimate the LAN IP of the PoC provider's PC. It does not actually connect to 8.8.8.8 (a UDP socket
    does not send packets even when connected); it asks the OS routing table 'which interface would you use
    to reach this destination?' and only reads that interface's local IP."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
        finally:
            s.close()
    except Exception:
        return "Could not determine (check it yourself in the terminal with ipconfig (Windows) / ifconfig or ip addr (Mac/Linux))"


# Same category definitions as DOMAINS in index.html.
CATEGORIES = [
    {
        "id": "faq",
        "label": "💬 FAQ Questions",
        "description": "Ask about how to use the service, policies, and so on, and get an answer. Urgent inquiries are automatically escalated to a staff member.",
        "placeholder": "e.g., How do I request a refund?",
        "examples": ["What is the refund procedure?", "I forgot my password, tell me how to reset it"],
    },
    {
        "id": "comment",
        "label": "📝 Comment & Feedback Analysis",
        "description": "Summarizes and analyzes the sentiment of customer comments/reviews, and for negative feedback also looks up the order status.",
        "placeholder": "e.g., Delivery was way too late and the packaging was a mess. My order number is A1001.",
        "examples": [
            "Much better than I expected! I'll buy again next time.",
            "I'd like to ask about a refund, I think the order number was A1002.",
        ],
    },
    {
        "id": "docs",
        "label": "📚 Internal Document Search",
        "description": "Answers based on internal policy and regulation documents (RAG). It does not answer anything not found in the documents.",
        "placeholder": "e.g., How many times a week can I work from home?",
        "examples": ["How many days of annual leave can be carried over?", "Tell me how to apply for remote work"],
    },
    {
        "id": "external",
        "label": "🌐 External Information Search",
        "description": "Use this for questions that need a real-time web search (e.g., weather). It looks up the latest information not in internal documents.",
        "placeholder": "e.g., How's the weather in Seoul today?",
        "examples": ["How's the weather in Busan today?", "Tell me tomorrow's weather in Seoul"],
    },
]

# Same mapping as groundingFor() in index.html: actually called Tool name -> human-readable description
GROUNDING_LABELS = {
    "answer_faq_question": "Answered based on FAQ knowledge.",
    "analyze_and_route_comment": "Answered using the comment analysis results.",
    "search_docs": "Answered by searching internal documents.",
    "get_weather": "Reflected real-time web search results.",
}


def _grounding_footer(tool_calls: list[str]) -> str:
    if not tool_calls:
        return "\n\n---\n✅ *The Agent answered directly without calling any tool.*"
    names = list(dict.fromkeys(tool_calls))  # remove duplicates while preserving order
    label = GROUNDING_LABELS.get(names[0], f"Answered using {len(names)} tools.")
    return f"\n\n---\n✅ *{label}* (tools executed: {', '.join(names)})"


def make_respond_fn(agent):
    """Instead of making a separate function per tab, reuse a common handler that captures the agent in a closure."""

    def respond(message: str, history: list[dict], thread_id: str):
        if not message or not message.strip():
            return history, ""

        try:
            result = agent.invoke(
                {"messages": [("user", message)]},
                config={"configurable": {"thread_id": thread_id}},
            )
            final_message = result["messages"][-1]
            tool_calls: list[str] = []
            for msg in result["messages"]:
                calls = getattr(msg, "tool_calls", None)
                if calls:
                    tool_calls.extend(c["name"] for c in calls)
            reply = final_message.content + _grounding_footer(tool_calls)
        except Exception as e:  # so that model/Tool call failures are shown on screen as is
            reply = f"⚠️ An error occurred: {e}"

        history = history + [
            {"role": "user", "content": message},
            {"role": "assistant", "content": reply},
        ]
        return history, ""

    return respond


def new_session():
    # Issue a new thread_id and also clear the on-screen chat history (same behavior as
    # the "Start new chat" button in index.html).
    return str(uuid.uuid4()), []


def build_demo(agent) -> gr.Blocks:
    respond = make_respond_fn(agent)
    thread_states: list[gr.State] = []

    with gr.Blocks(title="Knowledge Center (Gradio Demo)") as demo:
        gr.Markdown(
            "## 🗂️ Knowledge Center — Unified In-house AI Assistant (Gradio Demo)\n"
            "Reuses the Agent that integrates patterns ①–⑧ as is. It loads exactly the same "
            "`build_unified_agent()` as the FastAPI + index.html version, so the internal behavior is identical, "
            "and it is wrapped in Gradio so it can be launched more lightly for practice and demos."
        )

        with gr.Accordion("ℹ️ How to use", open=False):
            gr.Markdown(
                "- Select one of the tabs below and enter your question.\n"
                "- Which feature is actually used is decided by the Agent itself based on the message "
                "— tabs are for guidance and for separating conversation context.\n"
                "- `tools executed` below each answer shows the Tools that were actually called.\n"
                "- Each tab has its own conversation context (session), so they do not mix.\n"
                "- This demo stores conversations only in process memory, so restarting the server "
                "erases the chat history."
            )

        with gr.Tabs():
            for cat in CATEGORIES:
                with gr.Tab(cat["label"]):
                    gr.Markdown(cat["description"])

                    thread_state = gr.State(None)
                    thread_states.append(thread_state)

                    # From Gradio 6.x, Chatbot uses the role/content dictionary (messages) format
                    # by default, so a separate type="messages" argument is not needed (a difference from older versions).
                    chatbot = gr.Chatbot(height=420, show_label=False)
                    msg_box = gr.Textbox(placeholder=cat["placeholder"], show_label=False)

                    with gr.Row():
                        send_btn = gr.Button("Send", variant="primary")
                        new_btn = gr.Button("🔄 Start new chat")

                    gr.Examples(examples=cat["examples"], inputs=msg_box, label="Example questions")

                    msg_box.submit(respond, [msg_box, chatbot, thread_state], [chatbot, msg_box])
                    send_btn.click(respond, [msg_box, chatbot, thread_state], [chatbot, msg_box])
                    new_btn.click(new_session, None, [thread_state, chatbot])

        # Each time a session (browser tab) is opened, issue a different thread_id for each category.
        # The reason for using gr.State(None) as the default and filling it here is that if a uuid
        # were generated only once at module load time (e.g., gr.State(str(uuid.uuid4()))),
        # multiple users connecting at the same time would share the same thread_id
        # — demo.load() runs again for every connection (session), so this problem does not occur.
        demo.load(
            fn=lambda: tuple(str(uuid.uuid4()) for _ in thread_states),
            inputs=None,
            outputs=thread_states,
        )

    return demo


def main() -> None:
    _check_required_env()

    print("[startup] Initializing the Agent (including RAG embeddings, this may take a few seconds)...")
    agent = build_unified_agent()
    print("[startup] Agent ready.")

    demo = build_demo(agent)
    # Even if multiple participants send questions at the same time, Gradio queues the requests and processes them in order
    # (prevents responses from getting mixed up or the server simply dropping requests under concurrent access).
    demo.queue()

    # Only when GRADIO_SERVER_PORT is intentionally specified is that "single" port tried.
    # If not specified, None is passed so that Gradio scans up to 100 ports starting from 7860 by itself
    # to find a free one — even if an instance you thought you had stopped is still
    # running and 7860 is taken, instead of dying with a "Cannot find empty port" error
    # it automatically moves on to 7861, 7862, ... (no need to manually kill the previous process
    # every time).
    port_env = os.getenv("GRADIO_SERVER_PORT")
    requested_port = int(port_env) if port_env else None

    auth = _get_classroom_auth()
    if auth is None:
        print(
            "[Warning] GRADIO_AUTH_USER / GRADIO_AUTH_PASS are not set, so "
            "the app runs in a state where anyone who knows the URL can connect without a password. "
            "Be careful not to let the URL leak outside the classroom, or fill in both values in .env "
            "and run again."
        )

    # server_name="0.0.0.0": opens the server on all network interfaces of this computer so that
    # other devices on the same Wi-Fi (participants' laptops/phones) can connect.
    # (If left at the default "127.0.0.1", it opens only on the service provider's own computer.)
    #
    # prevent_thread_lock=True: makes launch() return immediately (without blocking)
    # as soon as the server starts. With the default (False), the launch() call itself
    # blocks until the server shuts down, so the code below that reads the actually bound port and
    # prints the LAN address would not run until the server stops.
    demo.launch(server_name="0.0.0.0", server_port=requested_port, auth=auth, prevent_thread_lock=True)

    # The actually bound port is filled into demo.server_port only after launch() is called
    # (because the requested port may have been taken and it may have moved to another port automatically,
    # the guidance message must be printed with the actual value *after* launch()).
    actual_port = demo.server_port
    lan_ip = _get_lan_ip()
    if requested_port is not None and actual_port != requested_port:
        print(f"[startup] Note: port {requested_port} was in use, so it was opened on port {actual_port} instead.")
    print(f"[startup] LAN address of this computer: http://{lan_ip}:{actual_port}")
    print("[startup] Share the address above with participants on the same internal network.")
    print(f"[startup] The service provider can also connect via http://127.0.0.1:{actual_port}.")
    print("[startup] To stop, press Ctrl+C in this terminal.")

    # Because it was launched with prevent_thread_lock=True, if we do not wait here explicitly,
    # the main thread ends immediately and the server shuts down with it. block_thread()
    # stays here until Ctrl+C (or server shutdown) arrives.
    demo.block_thread()


if __name__ == "__main__":
    main()
