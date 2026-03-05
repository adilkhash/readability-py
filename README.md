# readability-python

Python 3.13+ port of [Mozilla's Readability.js](https://github.com/mozilla/readability) — the library that powers Firefox Reader View. Extracts the main article content and metadata from any web page.

## Features

- Faithful port of the JS scoring algorithm, regex patterns, and constants
- `Readability.parse()` returns title, byline, content, excerpt, language, direction, site name, and published time
- `is_probably_readerable()` quickly determines whether a page is likely to have extractable article content
- Tested against all 130 official JS test fixtures

## Installation

Requires Python 3.13+. Uses [justhtml](https://github.com/EmilStenstrom/justhtml) for HTML parsing.

```bash
uv add "readability-python @ git+https://github.com/..."
```

Or install from source:

```bash
git clone https://github.com/.../readability-python
cd readability-python
uv sync
```

## Usage

```python
import urllib.request
from justhtml import JustHTML
from readability import Readability, is_probably_readerable

html = urllib.request.urlopen("https://example.com/article").read().decode()
doc = JustHTML(html, sanitize=False)

if is_probably_readerable(doc):
    article = Readability(doc, url="https://example.com/article").parse()
    print(article["title"])
    print(article["byline"])
    print(article["content"])   # HTML string
    print(article["excerpt"])
    print(article["lang"])
```

### `Readability(doc, **options)`

| Option | Type | Default | Description |
|---|---|---|---|
| `url` | `str` | `""` | Base URL of the document (used to resolve relative links) |
| `debug` | `bool` | `False` | Log debug messages to stderr |
| `max_elems_to_parse` | `int` | `0` | Raise `ValueError` if DOM has more elements than this (0 = unlimited) |
| `nb_top_candidates` | `int` | `5` | Number of top candidates to consider |
| `char_threshold` | `int` | `500` | Minimum article character count; retry with looser flags if below this |
| `keep_classes` | `bool` | `False` | Preserve all CSS classes in output |
| `classes_to_preserve` | `list` | `[]` | CSS class names to keep even when `keep_classes=False` |
| `disable_json_ld` | `bool` | `False` | Skip JSON-LD metadata extraction |
| `serializer` | `callable` | `None` | Custom serializer for `content` field (default: innerHTML) |
| `allowed_video_regex` | `re.Pattern` | `None` | Regex matching video embed URLs to keep |
| `link_density_modifier` | `float` | `0.0` | Adjustment added to link density thresholds |

### `parse()` return value

Returns `None` if no article content could be extracted, otherwise a dict:

```python
{
    "title":         str,        # Article title
    "byline":        str | None, # Author / byline
    "dir":           str | None, # Text direction ("ltr" / "rtl")
    "lang":          str | None, # Language from <html lang="...">
    "content":       str,        # Cleaned HTML of the article body
    "textContent":   str,        # Plain text of the article body
    "length":        int,        # Character count of textContent
    "excerpt":       str | None, # Article description / first paragraph
    "siteName":      str | None, # Site name from metadata
    "publishedTime": str | None, # ISO 8601 publish date from metadata
}
```

### `is_probably_readerable(doc, **options)`

Quick pre-check that avoids running the full extraction on pages that have no article content (search results, homepages, login pages, etc.).

```python
from readability import is_probably_readerable

doc = JustHTML(html, sanitize=False)
print(is_probably_readerable(doc))  # True / False
```

| Option | Type | Default | Description |
|---|---|---|---|
| `min_content_length` | `int` | `140` | Minimum text length per node to contribute to score |
| `min_score` | `float` | `20.0` | Minimum cumulative score to return `True` |
| `visibility_checker` | `callable` | `None` | `fn(node) -> bool`; defaults to checking `display:none`, `hidden`, `aria-hidden` |

## Running the Tests

The test suite uses the 130 HTML fixtures from the JS repository. Clone it alongside this repo:

```
C:\projects\
  readability\          ← JS repo (test fixtures live here)
  readability-python\   ← this repo
```

```bash
cd readability-python
uv run pytest            # all tests
uv run pytest -n auto    # parallel
uv run pytest -x -v      # stop on first failure, verbose
```

Expected result: **1448 passed, 2 xfailed**

The 2 xfailed tests reflect known HTML parser differences between justhtml and JSDOM:
- `test_excerpt[table-style-attributes]` — justhtml's HTML5 parser foster-parents table content differently, changing which paragraph is selected as the excerpt
- `test_readerable[hukumusume]` — justhtml drops whitespace-only text nodes between `<br>` elements, reducing a node's text length below the readerable threshold

## Differences from Readability.js

This is a faithful port but a few behaviors differ due to the HTML parser:

- **justhtml vs JSDOM**: HTML5 parsing edge cases (table foster-parenting, whitespace text nodes) can produce a slightly different DOM for malformed or unusual HTML
- **No `DocumentFragment`**: Python uses plain lists where JS uses `DocumentFragment`
- **Score storage**: Stored in an external `dict` keyed by `id(node)` rather than directly on DOM nodes (justhtml uses `__slots__`)

## License

Apache License 2.0 — same as the original [Readability.js](https://github.com/mozilla/readability/blob/main/LICENSE).
