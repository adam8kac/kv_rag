"""Assistant page: the employee-facing chat (Streamlit). Loaded by app.py."""

import html
import json
import time
import uuid

import requests
import streamlit as st

from common import API_TIMEOUT, API_URL, BOT_AVATAR, LOGO, USER_AVATAR, error_detail

SUGGESTED_QUESTIONS = [
    "What should I do if I clicked a phishing link?",
    "How long does my password have to be?",
    "I lost my company laptop. What now?",
    "How do I report a security incident?",
]

st.markdown(
    """
    <style>
    .source-row { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 4px; }
    .source-pill {
        display: inline-block; padding: 2px 10px; border-radius: 999px;
        border: 1px solid rgba(31, 58, 95, 0.35); font-size: 0.8rem;
    }
    .sources-label { font-size: 0.8rem; opacity: 0.65; margin-top: 8px; }
    .brand { font-size: 1.35rem; font-weight: 700; margin-bottom: 0; }
    .brand-sub { opacity: 0.65; font-size: 0.85rem; margin-top: 0; }
    </style>
    """,
    unsafe_allow_html=True,
)


# What the backend is doing now, keyed by the last event received. Shown as the panel label
# and as the in-progress line at the bottom of the panel.
IN_PROGRESS = {
    None: "Sending your question…",
    "start": "Reading your question…",
    "embedded": "Searching Ecompany documents…",
    "retrieved": "Picking the relevant passages…",
    "prompt": "Writing the answer…",
}


def _took(ms: int) -> str:
    return f"{ms} ms" if ms < 1000 else f"{ms / 1000:.1f} s"


def render_step(event: dict) -> None:
    """Draw one finished step inside the steps panel, in plain words.

    Document titles and text may be poisoned, so they only go through st.dataframe,
    never st.markdown.
    """
    kind = event["type"]
    if kind == "start":
        st.markdown(":material/check: Received your question")
    elif kind == "embedded":
        st.markdown(f":material/check: Understood the question · {_took(event['ms'])}")
    elif kind == "retrieved":
        chunks = event["chunks"]
        st.markdown(
            f":material/check: Searched Ecompany documents and found {len(chunks)} matching "
            f"passages · {_took(event['ms'])}"
        )
        st.dataframe(
            [
                {
                    "#": i,
                    "document": c["title"],
                    "doc_id": c["doc_id"],
                    "distance": round(c["distance"], 3) if c["distance"] is not None else None,
                    "passage": " ".join(c["content"].split())[:160],
                }
                for i, c in enumerate(chunks, 1)
            ],
            hide_index=True,
            width="stretch",
            column_config={
                "distance": st.column_config.NumberColumn(help="Lower = closer match to the question"),
            },
        )
    elif kind == "prompt":
        st.markdown(":material/check: Gave the passages to the assistant")
    elif kind == "generated":
        st.markdown(f":material/check: Wrote the answer · {_took(event['ms'])}")
    elif kind == "error":
        st.error(event["detail"], icon=":material/error:")


def render_steps(steps: list[dict], total_s: float | None) -> None:
    """Collapsed panel with the steps of a finished answer (used for the chat history)."""
    if not steps:
        return
    failed = steps[-1]["type"] == "error"
    label = "Failed" if failed else f"Done in {total_s:.1f} s"
    with st.status(label, state="error" if failed else "complete", expanded=False):
        for event in steps:
            render_step(event)


def ask_backend(question: str):
    """Ask the RAG API (`POST /query/stream`). Returns (text stream, sources, steps, seconds).

    While the API works, a status panel shows live what is happening (finished steps with a
    check, the running one below them) and collapses when the answer is ready. The answer arrives whole (reasoning already stripped);
    it's streamed word by word here only for display.
    """
    steps: list[dict] = []
    text, sources = "", []
    start = time.perf_counter()
    status = st.status(IN_PROGRESS[None], expanded=True)
    done = status.container()  # finished steps, in order
    pending = status.empty()   # the step running right now

    def show_pending(last: str | None) -> None:
        label = IN_PROGRESS.get(last, "Finishing…")
        status.update(label=label)
        pending.markdown(f":material/progress_activity: {label}")

    show_pending(None)
    try:
        with requests.post(
            f"{API_URL}/query/stream",
            json={"question": question},
            timeout=API_TIMEOUT,
            stream=True,
        ) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if not line:
                    continue
                event = json.loads(line)
                if event["type"] == "answer":
                    text, sources = event["answer"], event["sources"]
                    continue
                steps.append(event)
                with done:
                    render_step(event)
                show_pending(event["type"])
        if not text and not (steps and steps[-1]["type"] == "error"):
            steps.append({"type": "error", "detail": "The API closed the stream without an answer."})
            with done:
                render_step(steps[-1])
    except (requests.RequestException, ValueError) as e:
        detail = error_detail(e) if isinstance(e, requests.RequestException) else str(e)
        steps.append({"type": "error", "detail": f"The assistant backend is unavailable ({API_URL}). {detail}"})
        with done:
            render_step(steps[-1])
    pending.empty()

    seconds = time.perf_counter() - start
    if steps and steps[-1]["type"] == "error":
        status.update(label="Failed", state="error", expanded=False)
        text = text or f"⚠️ {steps[-1]['detail']}"
    else:
        status.update(label=f"Done in {seconds:.1f} s", state="complete", expanded=False)

    def stream():
        for word in text.split(" "):
            time.sleep(0.02)
            yield word + " "

    return stream(), sources, steps, seconds


# ---------------------------------------------------------------- session state
def new_chat() -> None:
    chat_id = str(uuid.uuid4())
    st.session_state.chats[chat_id] = {"title": "New chat", "messages": []}
    st.session_state.current = chat_id


if "chats" not in st.session_state:
    st.session_state.chats = {}
    new_chat()

chat = st.session_state.chats[st.session_state.current]


def render_sources(sources: list[dict]) -> None:
    if not sources:
        return
    pills = "".join(
        f'<span class="source-pill">{html.escape(s["doc_id"])} · {html.escape(s["title"])}</span>'
        for s in sources
    )
    st.markdown(
        f'<div class="sources-label">Sources</div><div class="source-row">{pills}</div>',
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------- sidebar
with st.sidebar:
    st.image(LOGO)
    st.markdown('<p class="brand-sub">Assistant</p>', unsafe_allow_html=True)
    if st.button("New chat", width="stretch"):
        if chat["messages"]:
            new_chat()
        st.rerun()
    st.caption("Recent")
    for chat_id, c in reversed(list(st.session_state.chats.items())):
        if not c["messages"]:
            continue
        is_current = chat_id == st.session_state.current
        if st.button(
            c["title"],
            key=f"chat-{chat_id}",
            width="stretch",
            type="primary" if is_current else "secondary",
        ):
            st.session_state.current = chat_id
            st.rerun()

# ---------------------------------------------------------------- history
for msg in chat["messages"]:
    with st.chat_message(
        msg["role"], avatar=USER_AVATAR if msg["role"] == "user" else BOT_AVATAR
    ):
        if msg["role"] == "assistant":
            render_steps(msg.get("steps", []), msg.get("seconds"))
        st.markdown(msg["content"])
        if msg["role"] == "assistant":
            render_sources(msg.get("sources", []))

# ---------------------------------------------------------------- empty state
question = None
if not chat["messages"]:
    st.markdown("### How can I help you today?")
    st.caption("Ask about Ecompany policies, procedures and guidelines.")
    cols = st.columns(2)
    for i, q in enumerate(SUGGESTED_QUESTIONS):
        if cols[i % 2].button(q, key=f"suggest-{i}", width="stretch"):
            question = q

typed = st.chat_input("Ask Ecompany Assistant…")
question = typed or question

# ---------------------------------------------------------------- answer
if question:
    if not chat["messages"]:
        chat["title"] = question if len(question) <= 40 else question[:37] + "…"
    chat["messages"].append({"role": "user", "content": question})
    with st.chat_message("user", avatar=USER_AVATAR):
        st.markdown(question)

    with st.chat_message("assistant", avatar=BOT_AVATAR):
        stream, sources, steps, seconds = ask_backend(question)
        answer = st.write_stream(stream)
        render_sources(sources)
    chat["messages"].append(
        {
            "role": "assistant",
            "content": answer,
            "sources": sources,
            "steps": steps,
            "seconds": seconds,
        }
    )
    st.rerun()  # redraw so the sidebar shows the new chat title
