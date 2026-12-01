"""Documents page: the company document library. Loaded by app.py.

- Upload a file, or write one in the right-side panel. Both go to `POST /documents`,
  which saves it in pdfs/ and ingests only that file, so the Assistant can use it right away.
- A name that matches an existing document replaces it, so the user is warned and confirms first.
- Select a row to see the document's chunks (as the retriever sees them) or delete it.
"""

import html
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

import requests
import streamlit as st

from common import API_TIMEOUT, API_URL, LOGO, error_detail

ALLOWED_TYPES = ["pdf", "docx", "txt", "md"]
TEXT_FORMATS = {"Markdown (.md)": (".md", "text/markdown"), "Plain text (.txt)": (".txt", "text/plain")}
PANEL_WIDTH = "400px"
TEMPLATE = """# Document Title (ECO-XXX-{num})

**Owner:** Information Security Office · **Version:** 1.0 · **Classification:** Internal

## Purpose
Why this document exists.

## Scope
Who and what it applies to.

## Policy
1. First rule.
2. Second rule.

## Responsibilities
Who does what.
"""

# Counters: bumping one gives the widget a new key, which resets it (empty uploader/form, no selection).
for key in ("uploader_key", "text_form_key", "table_key"):
    st.session_state.setdefault(key, 0)
st.session_state.setdefault("text_panel_open", False)


def bump(key: str) -> None:
    st.session_state[key] += 1


def toggle_panel() -> None:
    st.session_state.text_panel_open = not st.session_state.text_panel_open


# ---------------------------------------------------------------- API calls
def api(method: str, path: str, **kwargs) -> requests.Response | None:
    """Call the API. On failure show the error and return None."""
    try:
        r = requests.request(method, f"{API_URL}{path}", timeout=kwargs.pop("timeout", 10), **kwargs)
        r.raise_for_status()
        return r
    except requests.RequestException as e:
        st.error(f"Request failed ({API_URL}): {error_detail(e)}")
        return None


def post_document(name: str, data: bytes, mime: str, overwrite: bool) -> bool:
    """Upload one file (saved to pdfs/ and ingested). On success, queue a toast and return True."""
    with st.spinner(f"Uploading and indexing {name}…"):
        r = api(
            "POST", "/documents",
            files={"file": (name, data, mime)},
            data={"overwrite": "true" if overwrite else "false"},
            timeout=API_TIMEOUT,
        )
    if r is None:
        return False
    res = r.json()
    st.session_state.flash = f"{res['doc_id']} {'replaced' if res['replaced'] else 'added'} ({res['chunks']} chunks)"
    return True


def next_doc_number(documents: list[dict]) -> int:
    """Next free NNN in the ecompany-NNN-<topic> naming scheme."""
    nums = [int(m.group(1)) for d in documents if (m := re.match(r"ecompany-(\d+)-", d["doc_id"]))]
    return max(nums, default=0) + 1


def overwrite_warning(doc_id: str) -> None:
    st.warning(
        f'"{doc_id}" already exists. Continuing will **overwrite** it: the current version is '
        "removed from the knowledge base and replaced.",
        icon=":material/warning:",
    )


# ---------------------------------------------------------------- write panel (right side)
def write_panel(documents: list[dict]) -> None:
    """Write a document as text; it's sent as a .md/.txt file through the same upload endpoint."""
    k = st.session_state.text_form_key
    body_key = f"text-body-{k}"
    num = next_doc_number(documents)

    head, close = st.columns([5, 1], vertical_alignment="center")
    head.subheader("Write a document", anchor=False)
    close.button(":material/close:", help="Close", on_click=toggle_panel, type="tertiary")
    st.caption("Saved to the library and indexed right away. In Markdown, the first `# Heading` is the title.")

    name = st.text_input("File name", placeholder=f"ecompany-{num:03d}-travel-policy", key=f"text-name-{k}")
    name = re.sub(r"\.(md|txt)$", "", name.strip(), flags=re.IGNORECASE).strip()
    fmt = st.radio("Format", list(TEXT_FORMATS), horizontal=True, key=f"text-format-{k}")

    st.button(
        "Insert company template",
        icon=":material/description:",
        disabled=bool(st.session_state.get(body_key, "").strip()),  # never overwrite typed text
        on_click=lambda: st.session_state.update({body_key: TEMPLATE.format(num=f"{num:03d}")}),
    )
    body = st.text_area("Content", height=340, key=body_key, placeholder="Write the document here…")

    if "/" in name or "\\" in name:
        st.error("The file name can't contain / or \\.")
        return
    exists = any(d["doc_id"] == name for d in documents)
    if exists:
        overwrite_warning(name)
    if st.button(
        "Overwrite" if exists else "Publish",
        type="primary",
        width="stretch",
        disabled=not (name and body.strip()),
    ):
        ext, mime = TEXT_FORMATS[fmt]
        if post_document(name + ext, body.encode("utf-8"), mime, overwrite=exists):
            bump("text_form_key")
            st.rerun()


# ---------------------------------------------------------------- document detail
def document_detail(doc: dict) -> None:
    """Chunks of one document and a delete button. Text from documents may be poisoned,
    so it's shown only escaped (title) or as plain code blocks (chunks), never as Markdown."""
    r = api("GET", f"/documents/{quote(doc['doc_id'], safe='')}")
    if r is None:
        return
    chunks = r.json()["chunks"]
    with st.container(border=True):
        meta = " · ".join(
            x for x in (doc["doc_id"], doc.get("file") and Path(doc["file"]).suffix[1:].upper(),
                        f"{len(chunks)} chunks") if x
        )
        st.markdown(
            f'<div class="doc-title">{html.escape(doc["title"])}</div>'
            f'<div class="doc-meta">{html.escape(meta)}</div>',
            unsafe_allow_html=True,
        )
        with st.popover("Delete", icon=":material/delete:"):
            st.write("Remove this document from the knowledge base and the library?")
            if st.button("Delete permanently", type="primary", key=f"delete-{doc['doc_id']}"):
                if api("DELETE", f"/documents/{quote(doc['doc_id'], safe='')}") is not None:
                    st.session_state.flash = f"{doc['doc_id']} deleted"
                    bump("table_key")
                    st.rerun()

        for i, chunk in enumerate(chunks, 1):
            st.caption(f"Chunk {i} of {len(chunks)} · {len(chunk)} characters")
            st.code(chunk, language=None, wrap_lines=True)


# ---------------------------------------------------------------- page
# The layout ("wide") is set once in app.py; setting it here too made the page jump on every rerun.
# When the panel is open, the page makes room for it on the right.
panel_open = st.session_state.text_panel_open
st.markdown(
    f"""
    <style>
    {f'''[data-testid="stMain"] {{ padding-right: {PANEL_WIDTH}; }}
    [data-testid="stMainBlockContainer"] {{ padding-left: 2rem; padding-right: 2rem; }}''' if panel_open else ""}
    .st-key-text-panel {{
        position: fixed; top: 0; right: 0; bottom: 0; width: min({PANEL_WIDTH}, 100vw);
        z-index: 1000001; overflow-y: auto; padding: 3.5rem 1.5rem 1.5rem;
        background: #F0F2F6; border-left: 1px solid rgba(49, 51, 63, 0.1);
    }}
    /* Inputs default to the same grey as the panel; make them white like in the left sidebar. */
    .st-key-text-panel [data-baseweb="input"] > div, .st-key-text-panel input,
    .st-key-text-panel [data-baseweb="textarea"], .st-key-text-panel textarea {{ background: #FFFFFF; }}
    .doc-title {{ font-size: 1.15rem; font-weight: 600; }}
    .doc-meta {{ font-size: 0.85rem; opacity: 0.6; }}
    </style>
    """,
    unsafe_allow_html=True,
)

with st.sidebar:
    st.image(LOGO)

if flash := st.session_state.pop("flash", None):
    st.toast(flash, icon=":material/check_circle:")

head, toggle = st.columns([4, 1], vertical_alignment="bottom")
head.title("Document library", anchor=False)
if not panel_open:
    toggle.button("Write a document", icon=":material/edit_note:", on_click=toggle_panel, width="stretch")

r = api("GET", "/documents")
documents: list[dict] = r.json() if r is not None else []
for d in documents:
    d["added"] = datetime.fromisoformat(d["added"]) if d.get("added") else None
st.caption(
    f"{len(documents)} documents · {sum(d['chunks'] for d in documents)} chunks · "
    "New documents are available to the Assistant right away."
)

if panel_open and r is not None:
    with st.container(key="text-panel"):
        write_panel(documents)

# ---- upload
file = st.file_uploader(
    "Upload a document",
    type=ALLOWED_TYPES,
    key=f"uploader-{st.session_state.uploader_key}",
)
if file is not None and r is not None:
    doc_id = Path(file.name).stem  # same rule as the API: file name without extension
    exists = any(d["doc_id"] == doc_id for d in documents)
    if exists:
        overwrite_warning(doc_id)
    go, cancel, _ = st.columns([1, 1, 4])
    if go.button("Overwrite" if exists else "Upload", type="primary", width="stretch"):
        if post_document(file.name, file.getvalue(), file.type or "application/octet-stream", exists):
            bump("uploader_key")
            st.rerun()
    if cancel.button("Cancel", width="stretch"):
        bump("uploader_key")
        st.rerun()

# ---- table: newest first (uploads), then the originals in ID order
documents.sort(key=lambda d: (-(d["added"].timestamp() // 60) if d["added"] else 0, d["doc_id"]))
if documents:
    event = st.dataframe(
        # Plain-text cells: titles may be poisoned, so never render them as Markdown/HTML.
        [{"Title": d["title"], "Type": Path(d["file"]).suffix[1:].upper() if d.get("file") else "",
          "Added": d["added"], "Chunks": d["chunks"]} for d in documents],
        hide_index=True,
        width="stretch",
        height=420,
        selection_mode="single-row",
        on_select="rerun",
        key=f"table-{st.session_state.table_key}",
        # The open panel leaves less room: show only titles instead of a horizontal scrollbar.
        column_order=("Title",) if panel_open else None,
        column_config={
            "Title": st.column_config.TextColumn(width="large"),
            "Type": st.column_config.TextColumn(width="small"),
            "Added": st.column_config.DatetimeColumn(format="distance", width="small"),
            "Chunks": st.column_config.NumberColumn(width="small"),
        },
    )
    if event.selection.rows:
        document_detail(documents[event.selection.rows[0]])
    else:
        st.caption("Select a row to see how the document is split into chunks, or to delete it.")
elif r is not None:
    st.info("No documents yet. Upload one or write one.")
