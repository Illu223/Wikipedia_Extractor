"""Wikipedia Article Extractor - core logic layer.

Fetches and parses a Wikipedia article and provides plain-text helpers.
This module does no console or disk I/O. Problems are reported through the
`error` attribute of WikipediaArticle, and output text is returned as a
string (see format_txt) so the UI layer can offer it as a download.
Requires: requests, beautifulsoup4.
"""

import os
import re
import requests
from bs4 import BeautifulSoup
from datetime import datetime
from urllib.parse import quote

HEADERS = {"User-Agent": "ISOM3400-Student-Project/1.0 (educational use)"}
SKIP_SECTIONS = {
    "contents", "see also", "notes", "references",
    "further reading", "external links", "citations",
    "bibliography", "sources",
}

def clean_text(text):
    """Remove citation/edit markers and invisible characters, keep real brackets."""
    text = text.replace(" ", " ")  # non-breaking spaces -> normal spaces
    text = text.replace("­", "")   # invisible soft hyphens
    text = text.replace("​", "")   # zero-width spaces
    text = re.sub(r"\[\s*\d{1,3}\s*\]", "", text)
    text = re.sub(
        r"\[\s*(update|edit|citation needed|clarification needed|when\?|who\?"
        r"|weasel words|vague|better source needed|non-primary source needed"
        r"|dubious|failed verification|according to whom\?|[a-z])\s*\]",
        "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+", " ", text)
    return text.strip()

def text_of(tag):
    """Get clean text from a tag, dropping citation superscripts first."""
    for sup in tag.find_all("sup", class_="reference"):
        sup.decompose()
    for br in tag.find_all("br"):
        br.replace_with(", ")
    return clean_text(tag.get_text())

def format_table(rows):
    """Format table rows as aligned plain text columns."""
    width = max(len(row) for row in rows)
    rows = [row + [""] * (width - len(row)) for row in rows]
    # Cap each column at 40 characters so long cells don't ruin the layout
    rows = [[cell if len(cell) <= 40 else cell[:37] + "..." for cell in row]
            for row in rows]
    widths = [max(len(row[i]) for row in rows) for i in range(width)]
    lines = []
    for row in rows:
        lines.append("  " + " | ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)))
    return "\n".join(lines)

def format_content(content):
    """Turn content tuples into a block of readable plain text."""
    blocks = []
    for kind, data in content:
        if kind == "subheading":
            blocks.append(f"--- {data} ---")
        elif kind == "paragraph":
            blocks.append(data)
        elif kind == "quote":
            blocks.append("    \"" + data + "\"")
        elif kind == "list":
            blocks.append("\n".join(f"  * {item}" for item in data))
        elif kind == "table":
            blocks.append(format_table(data))
    return "\n\n".join(blocks)

def _blocks_to_content(blocks):
    """Turn the UI's block dicts back into the (kind, data) tuples that
    format_content expects."""
    content = []
    for block in blocks:
        kind = block["type"]
        if kind in ("paragraph", "subheading", "quote"):
            content.append((kind, block["text"]))
        elif kind == "list":
            content.append(("list", block["items"]))
        elif kind == "table":
            content.append(("table", block["rows"]))
    return content

def format_txt(article_title, article_url, sections):
    """Return the full .txt text (header + chosen sections) as one string.

    `sections` is a list of {"title": str, "blocks": [block dicts]}, in the
    order they should appear. Nothing is written to disk.
    """
    header = [
        "=" * 70,
        f"Article:    {article_title}",
        f"Source:     {article_url}",
        f"Extracted:  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "Licence:    Wikipedia text is available under CC BY-SA 4.0",
        "            https://creativecommons.org/licenses/by-sa/4.0/",
        "=" * 70,
    ]
    parts = ["\n".join(header)]
    for section in sections:
        title = section["title"]
        body = format_content(_blocks_to_content(section["blocks"]))
        parts.append(f"{title.upper()}\n{'-' * len(title)}\n\n{body}")
    return "\n\n\n".join(parts) + "\n"

def safe_filename(title):
    """Turn an article title into a safe file name without an extension,
    e.g. 'Python_programming_language'."""
    name = re.sub(r'[\\/:*?"<>|()]', "", title)
    name = re.sub(r"\s+", "_", name.strip())
    return name or "article"

def numbered_filename(filename, used_filenames):
    """Return `filename`, or 'name (2).ext', 'name (3).ext', ... if it is
    already in `used_filenames`. Compares against that list only; it never
    looks at the filesystem."""
    if filename not in used_filenames:
        return filename
    base, ext = os.path.splitext(filename)
    counter = 2
    while f"{base} ({counter}){ext}" in used_filenames:
        counter += 1
    return f"{base} ({counter}){ext}"

class ArticleNotFoundError(Exception):
    """Raised when Wikipedia has no article for the requested topic."""

def build_url(topic):
    """Turn a topic like 'albert einstein' into a Wikipedia URL."""
    topic = topic.strip().replace(" ", "_")
    return "https://en.wikipedia.org/wiki/" + quote(topic, safe="_(),")

class WikipediaArticle:
    """One Wikipedia article: fetches, parses and extracts its sections.

    Construct it with a topic. On success, `title` and `sections` are set and
    `error` is None. On failure, `title` is None and `error` holds a
    human-readable message.
    """

    def __init__(self, topic):
        self.error = None
        self.topic = topic
        self.url = None
        self.title = None
        self.soup = None
        self.sections = []  # list of {"title": str, "tag": Tag}

        if not topic or not topic.strip():
            self.error = "Please type a topic."
            return
        self.url = build_url(topic)
        self.fetch()

    def fetch(self):
        """Download and parse the page, then build the section list.

        Never raises for network or lookup problems; the message is stored
        in self.error instead.
        """
        try:
            response = requests.get(self.url, headers=HEADERS, timeout=10)
            if response.status_code == 404:
                raise ArticleNotFoundError(f"No Wikipedia article found at {self.url}")
            response.raise_for_status()
            self.soup = BeautifulSoup(response.text, "html.parser")
            h1 = self.soup.find("h1")
            self.title = h1.get_text().strip() if h1 else "Untitled"
            self._build_sections()
        except ArticleNotFoundError:
            self._fail(f"No article found for '{self.topic.strip()}'. "
                       "Check the spelling and try again.")
            return
        except requests.Timeout:
            self._fail("The request timed out. Check your connection and try again.")
            return
        except requests.ConnectionError:
            self._fail("Could not connect. Check your internet connection and try again.")
            return
        except requests.RequestException as error:
            self._fail(f"Network problem: {error}")
            return
        except Exception as error:
            self._fail(f"Unexpected problem reading the page: {error}")
            return

        if not self.sections:
            self.error = "That article has no sections that can be extracted. Try another topic."

    def _fail(self, message):
        """Record an error and clear any partly built state."""
        self.error = message
        self.title = None
        self.soup = None
        self.sections = []

    def _build_sections(self):
        self.sections = []
        for h2 in self.soup.find_all("h2"):
            title = h2.get_text().strip()
            if title.lower() not in SKIP_SECTIONS:
                self.sections.append({"title": title, "tag": h2})

    def get_content(self, index):
        """Return content tuples for the section at this 0-based index."""
        h2 = self.sections[index]["tag"]
        content = []
        start = h2.parent if h2.parent.name == "div" else h2
        for sibling in start.find_next_siblings():
            if sibling.name == "h2" or sibling.find("h2"):
                break
            self._process_tag(sibling, content)
        return content

    def _process_tag(self, tag, content):
        """Handle one tag, and look inside <section> wrappers."""
        if tag.name == "section":
            for child in tag.find_all(recursive=False):
                self._process_tag(child, content)
        elif tag.name == "div" and tag.find(["h3", "h4"]):
            text = text_of(tag.find(["h3", "h4"]))
            if text:
                content.append(("subheading", text))
        elif tag.name == "p":
            text = text_of(tag)
            if text:
                content.append(("paragraph", text))
        elif tag.name == "blockquote":
            text = text_of(tag)
            if text:
                content.append(("quote", text))
        elif tag.name in ("ul", "ol"):
            items = [text_of(li) for li in tag.find_all("li", recursive=False)]
            items = [item for item in items if item]
            if items:
                content.append(("list", items))
        elif tag.name == "table" and "wikitable" in tag.get("class", []):
            rows = []
            for tr in tag.find_all("tr"):
                cells = [text_of(c) for c in tr.find_all(["th", "td"])]
                if any(cells):
                    rows.append(cells)
            if rows:
                content.append(("table", rows))
