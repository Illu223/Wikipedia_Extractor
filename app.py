"""Wikipedia Article Extractor - Streamlit UI.

Stages: search -> select sections -> extract -> preview -> download.
"""

import streamlit as st

from wikipedia_extractor_core import (
    WikipediaArticle,
    format_txt,
    numbered_filename,
    safe_filename,
)

st.set_page_config(page_title="Wikipedia Extractor", layout="wide")

# ---------------------------------------------------------------------------
# Session state: None for scalars, [] for lists. Only set if not already present.
# ---------------------------------------------------------------------------
DEFAULTS = {
    "article": None,               # the WikipediaArticle from the last search
    "searched_topic": None,        # the topic last submitted
    "titles": [],                  # section titles available in the multiselect
    "selected": [],                # titles the user picked
    "sections": [],                # extracted sections: [{"title": str, "blocks": [...]}]
    "downloaded_filenames": [],    # file names downloaded in this session
}
for key, default in DEFAULTS.items():
    if key not in st.session_state:
        # Copy lists so each session gets its own list object
        st.session_state[key] = list(default) if isinstance(default, list) else default


# ---------------------------------------------------------------------------
# Small adapters between the core class and the UI.
# The core class is used as-is; these only reshape what it returns.
# ---------------------------------------------------------------------------
def section_titles(article):
    """Titles of the extractable sections, in page order."""
    return [section["title"] for section in article.sections]


def to_blocks(content):
    """Convert the core's (kind, data) tuples into dicts for display."""
    blocks = []
    for kind, data in content:
        if kind == "paragraph":
            blocks.append({"type": "paragraph", "text": data})
        elif kind == "subheading":
            blocks.append({"type": "subheading", "text": data})
        elif kind == "quote":
            blocks.append({"type": "quote", "text": data})
        elif kind == "list":
            # The core does not record ordered vs unordered, so use bullets.
            blocks.append({"type": "list", "items": data, "ordered": False})
        elif kind == "table":
            blocks.append({"type": "table", "rows": data})
    return blocks


def extract_section(article, title):
    """Return {"title": ..., "blocks": [...]} for one section title."""
    index = section_titles(article).index(title)
    return {"title": title, "blocks": to_blocks(article.get_content(index))}


def md_safe(text):
    """Stop '$' from being treated as LaTeX when shown as markdown."""
    return text.replace("$", r"\$")


def record_download(filename):
    """on_click callback: remember the file name that was just downloaded.

    Callbacks run before the page reruns, so the list is already updated
    when the page redraws.
    """
    st.session_state.downloaded_filenames.append(filename)


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------
with st.sidebar:
    st.header("Wikipedia Extractor")
    if st.button("Start Over"):
        for key in list(st.session_state.keys()):
            del st.session_state[key]
        st.rerun()

# ---------------------------------------------------------------------------
# Main area
# ---------------------------------------------------------------------------
st.title("Wikipedia Article Extractor")

with st.form("search_form"):
    topic = st.text_input("Enter a topic", key="topic_input")
    submitted = st.form_submit_button("Search")

article_info_area = st.container()      # article title, URL / error
section_select_area = st.container()   # section multiselect
extract_button_area = st.container()    # Extract button
preview_area = st.container()           # text preview
download_area = st.container()          # download button

# ---------------------------------------------------------------------------
# Stage 1 - Search submit handler
# ---------------------------------------------------------------------------
if submitted:
    with st.spinner("Searching..."):
        article = WikipediaArticle(topic)
    st.session_state.article = article
    st.session_state.searched_topic = topic
    # A new search invalidates everything downstream
    st.session_state.selected = []
    st.session_state.sections = []
    if article.error:
        st.session_state.titles = []
    else:
        st.session_state.titles = section_titles(article)

# Result of the search, drawn from state so it survives later reruns
with article_info_area:
    current = st.session_state.article
    if current is not None:
        if current.error:
            st.error(current.error)
        else:
            st.success(f"Found article: {current.title}")
            st.write(current.url)

# ---------------------------------------------------------------------------
# Stage 2 - Select
# ---------------------------------------------------------------------------
with section_select_area:
    if st.session_state.titles:
        st.session_state.selected = st.multiselect(
            "Choose sections to extract",
            options=st.session_state.titles,
            default=st.session_state.selected,
        )

# ---------------------------------------------------------------------------
# Stage 3 - Extract
# ---------------------------------------------------------------------------
with extract_button_area:
    if st.session_state.titles:
        if st.button("Extract"):
            if not st.session_state.selected:
                st.warning("Please choose at least one section first.")
            else:
                article = st.session_state.article
                with st.spinner("Extracting..."):
                    st.session_state.sections = [
                        extract_section(article, t) for t in st.session_state.selected
                    ]

# ---------------------------------------------------------------------------
# Stage 4 - Preview
# ---------------------------------------------------------------------------
with preview_area:
    if st.session_state.sections:
        with st.container(border=True):
            for section in st.session_state.sections:
                st.markdown(f"### {md_safe(section['title'])}")
                if not section["blocks"]:
                    st.caption("(no extractable content)")
                for block in section["blocks"]:
                    kind = block["type"]
                    if kind == "paragraph":
                        st.write(md_safe(block["text"]))
                    elif kind == "subheading":
                        st.markdown(f"#### {md_safe(block['text'])}")
                    elif kind == "quote":
                        st.markdown("> " + md_safe(block["text"]))
                    elif kind == "list":
                        marker = "1." if block["ordered"] else "-"
                        for item in block["items"]:
                            st.markdown(f"{marker} {md_safe(item)}")
                    elif kind == "table":
                        st.dataframe(block["rows"])

# ---------------------------------------------------------------------------
# Stage 5 - Download
# ---------------------------------------------------------------------------
with download_area:
    loaded = st.session_state.article
    if st.session_state.sections and loaded is not None and not loaded.error:
        used = st.session_state.downloaded_filenames
        proposed = safe_filename(loaded.title) + ".txt"
        file_name = numbered_filename(proposed, used)  # checks the session list only

        if proposed in used:
            st.warning(
                "You already downloaded a file with this name in this session. "
                "Downloading again will add (2) to the name."
            )

        st.download_button(
            label="Download .txt",
            data=format_txt(loaded.title, loaded.url, st.session_state.sections),
            file_name=file_name,
            mime="text/plain",
            key="download_btn",
            on_click=record_download,
            args=(file_name,),
        )

# ---------------------------------------------------------------------------
# Debug
# ---------------------------------------------------------------------------
st.write(st.session_state)
