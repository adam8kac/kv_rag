# ui/CLAUDE.md

UI guidance. Loaded together with the root `CLAUDE.md`, which covers ports, Docker and the environment.

## State

**Streamlit** app ("Ecompany Assistant"), connected to the backend at `API_URL` (default `http://localhost:8000`, override with the `API_URL` env var). `app.py` is only the router (`st.navigation`, `set_page_config`). Pages: `chat.py` (Assistant, `POST /query`) and `documents.py` (document portal: upload via `POST /documents`, list via `GET /documents`). Shared settings and `error_detail()` are in `common.py`.

## Run

Run it from this folder, because Streamlit reads `.streamlit/config.toml` (light theme, primary color `#D6051C`, minimal toolbar, no usage stats) from the working directory:
```bash
streamlit run app.py
```

## How the app works

- Chats live only in `st.session_state.chats` (`{chat_id: {"title", "messages"}}`). They're lost on reload, and there's no persistence.
- After each answer, the script calls `st.rerun()` so the sidebar shows the new chat title.
- Images (logo, avatars) come from `public/` and are resolved relative to `common.py`.
- Documents page (`documents.py`, wide layout, set in `app.py` per page: setting the layout from inside a page makes it jump on every rerun): upload, a document table, a detail view and a right-side "Write a document" panel. All API calls go through `api()`, which shows errors itself. Success messages are queued in `st.session_state.flash` and shown as a toast after the rerun.
  - Upload/write: the doc_id is the file name without extension (same rule as the API). An existing doc_id shows a warning and the button becomes Overwrite (`overwrite=true`); the API also refuses a duplicate with 409. Written text is sent as a `.md`/`.txt` file through the same `POST /documents` (`post_document()`). "Insert company template" fills the empty content field; the name placeholder suggests the next free `ecompany-NNN`.
  - Table: newest first (`added` = file time from the API), single-row selection. Selecting a row shows `document_detail()`: its chunks (`GET /documents/{id}`) and a Delete popover (`DELETE /documents/{id}`).
  - The panel is a keyed `st.container(key="text-panel")` pinned with CSS `position: fixed` (Streamlit has no right sidebar), toggled by `toggle_panel()`. When it's open, the main area gets `padding-right` equal to the panel width (smaller side padding too) and the table shows only Title, so nothing is hidden and there's no horizontal scrollbar.
  - Widgets are reset by bumping a counter in their key: `uploader_key`, `text_form_key`, `table_key`.
  - Upload limit 10 MB in `.streamlit/config.toml` (`server.maxUploadSize`), same as the API.
- Document titles and chunk texts may be poisoned: show them only through plain-text widgets (`st.dataframe`, `st.code`) or `html.escape`, never `st.markdown` on raw text.
- Sources are rendered as HTML pills with `unsafe_allow_html`. Any text from documents must stay wrapped in `html.escape`. Retrieved content may be **poisoned** in this lab, so never render it as raw HTML.

## Backend call

`ask_backend(question)` calls `POST /query/stream` (NDJSON, timeout 300 s per read) and returns `(text_stream, sources, steps, seconds)`. While the API works, an expanded `st.status` panel shows in plain words what is happening: finished steps with a check (`render_step`, one per event: start, embedded, retrieved with a table of the found passages, prompt, generated) and the running step below them (`IN_PROGRESS`). It collapses to "Done in X s" when the answer is ready. No system details (models, vector sizes, prompt text). The steps are saved with the message, so `render_steps` redraws the panel in the history. The full prompt is not shown, only its size. Chunk text and titles in the panel go only through `st.dataframe`, never `st.markdown`. The answer arrives whole and is streamed word by word only for display. On failure the panel shows the error, and the answer is a warning text with no sources. `sources` follows the root `CLAUDE.md` contract, and the backend has already stripped the `qwen3` `</think>` block.
