"""
Python port of Mozilla's Readability.js

Faithful port of the scoring algorithm, regex patterns, constants, and
public API. Uses justhtml for HTML parsing.
"""

import json
import math
import re
import urllib.parse
from typing import Callable

from justhtml import Element, Text

from ._dom_utils import (
    append_child,
    create_element,
    create_text_node,
    element_children,
    first_child,
    first_element_child,
    get_attribute,
    get_class_name,
    get_id,
    get_inner_html,
    get_style,
    get_text_content,
    insert_before,
    is_element,
    next_element_sibling,
    next_sibling,
    parse_fragment,
    previous_element_sibling,
    remove_attribute,
    remove_node,
    replace_child,
    set_attribute,
    set_inner_html,
)

# ---------------------------------------------------------------------------
# Module-level constants (mirrors Readability.prototype properties in JS)
# ---------------------------------------------------------------------------

FLAG_STRIP_UNLIKELYS = 0x1
FLAG_WEIGHT_CLASSES = 0x2
FLAG_CLEAN_CONDITIONALLY = 0x4

ELEMENT_NODE = 1
TEXT_NODE = 3

DEFAULT_MAX_ELEMS_TO_PARSE = 0
DEFAULT_N_TOP_CANDIDATES = 5
MINIMUM_TOP_CANDIDATES = 3
DEFAULT_TAGS_TO_SCORE = frozenset(["SECTION", "H2", "H3", "H4", "H5", "H6", "P", "TD", "PRE"])
DEFAULT_CHAR_THRESHOLD = 500

UNLIKELY_ROLES = frozenset(
    ["menu", "menubar", "complementary", "navigation", "alert", "alertdialog", "dialog"]
)

DIV_TO_P_ELEMS = frozenset(["BLOCKQUOTE", "DL", "DIV", "IMG", "OL", "P", "PRE", "TABLE", "UL"])

ALTER_TO_DIV_EXCEPTIONS = frozenset(["DIV", "ARTICLE", "SECTION", "P", "OL", "UL"])

PRESENTATIONAL_ATTRIBUTES = [
    "align", "background", "bgcolor", "border", "cellpadding",
    "cellspacing", "frame", "hspace", "rules", "style", "valign", "vspace",
]

DEPRECATED_SIZE_ATTRIBUTE_ELEMS = frozenset(["TABLE", "TH", "TD", "HR", "PRE"])

PHRASING_ELEMS = frozenset([
    "ABBR", "AUDIO", "B", "BDO", "BR", "BUTTON", "CITE", "CODE", "DATA",
    "DATALIST", "DFN", "EM", "EMBED", "I", "IMG", "INPUT", "KBD", "LABEL",
    "MARK", "MATH", "METER", "NOSCRIPT", "OBJECT", "OUTPUT", "PROGRESS",
    "Q", "RUBY", "SAMP", "SCRIPT", "SELECT", "SMALL", "SPAN", "STRONG",
    "SUB", "SUP", "TEXTAREA", "TIME", "VAR", "WBR",
])

CLASSES_TO_PRESERVE = ["page"]

HTML_ESCAPE_MAP = {"lt": "<", "gt": ">", "amp": "&", "quot": '"', "apos": "'"}

# ---------------------------------------------------------------------------
# Regular expressions (module-level singletons to avoid recompilation)
# ---------------------------------------------------------------------------

RE_UNLIKELY_CANDIDATES = re.compile(
    r"-ad-|ai2html|banner|breadcrumbs|combx|comment|community|cover-wrap|disqus|"
    r"extra|footer|gdpr|header|legends|menu|related|remark|replies|rss|shoutbox|"
    r"sidebar|skyscraper|social|sponsor|supplemental|ad-break|agegate|pagination|"
    r"pager|popup|yom-remote",
    re.IGNORECASE,
)
RE_OK_MAYBE_CANDIDATE = re.compile(
    r"and|article|body|column|content|main|mathjax|shadow",
    re.IGNORECASE,
)
RE_POSITIVE = re.compile(
    r"article|body|content|entry|hentry|h-entry|main|page|pagination|post|text|blog|story",
    re.IGNORECASE,
)
RE_NEGATIVE = re.compile(
    r"-ad-|hidden|^hid$| hid$| hid |^hid |banner|combx|comment|com-|contact|footer|"
    r"gdpr|masthead|media|meta|outbrain|promo|related|scroll|share|shoutbox|sidebar|"
    r"skyscraper|sponsor|shopping|tags|widget",
    re.IGNORECASE,
)
RE_EXTRANEOUS = re.compile(
    r"print|archive|comment|discuss|e[\-]?mail|share|reply|all|login|sign|single|utility",
    re.IGNORECASE,
)
RE_BYLINE = re.compile(r"byline|author|dateline|writtenby|p-author", re.IGNORECASE)
RE_REPLACE_FONTS = re.compile(r"<(\/?)font[^>]*>", re.IGNORECASE)
RE_NORMALIZE = re.compile(r"\s{2,}")
RE_VIDEOS = re.compile(
    r"//(?:www\.)?(?:(?:dailymotion|youtube|youtube-nocookie|player\.vimeo|v\.qq|bilibili|"
    r"live\.bilibili)\.com|(?:archive|upload\.wikimedia)\.org|player\.twitch\.tv)",
    re.IGNORECASE,
)
RE_SHARE_ELEMENTS = re.compile(r"(\b|_)(share|sharedaddy)(\b|_)", re.IGNORECASE)
RE_NEXT_LINK = re.compile(r"(next|weiter|continue|>([^\|]|$)|»([^\|]|$))", re.IGNORECASE)
RE_PREV_LINK = re.compile(r"(prev|earl|old|new|<|«)", re.IGNORECASE)
RE_TOKENIZE = re.compile(r"\W+")
RE_WHITESPACE = re.compile(r"^\s*$")
RE_HAS_CONTENT = re.compile(r"\S$")
RE_HASH_URL = re.compile(r"^#.+")
RE_SRCSET_URL = re.compile(r"(\S+)(\s+[\d.]+[xw])?(\s*(?:,|$))")
RE_B64_DATA_URL = re.compile(r"^data:\s*([^\s;,]+)\s*;\s*base64\s*,", re.IGNORECASE)
RE_COMMAS = re.compile(
    r"\u002C|\u060C|\uFE50|\uFE10|\uFE11|\u2E41|\u2E34|\u2E32|\uFF0C"
)
RE_JSON_LD_ARTICLE_TYPES = re.compile(
    r"^Article|AdvertiserContentArticle|NewsArticle|AnalysisNewsArticle|"
    r"AskPublicNewsArticle|BackgroundNewsArticle|OpinionNewsArticle|"
    r"ReportageNewsArticle|ReviewNewsArticle|Report|SatiricalArticle|"
    r"ScholarlyArticle|MedicalScholarlyArticle|SocialMediaPosting|BlogPosting|"
    r"LiveBlogPosting|DiscussionForumPosting|TechArticle|APIReference$"
)
RE_AD_WORDS = re.compile(
    r"^(ad(vertising|vertisement)?|pub(licit[eé])?|werb(ung)?|广告|Реклама|Anuncio)$",
    re.IGNORECASE | re.UNICODE,
)
RE_LOADING_WORDS = re.compile(
    r"^((loading|正在加载|Загрузка|chargement|cargando)(…|\.\.\.)?)$",
    re.IGNORECASE | re.UNICODE,
)
RE_SCHEMA_ORG = re.compile(r"^https?\:\/\/schema\.org\/?$")
RE_META_PROPERTY = re.compile(
    r"\s*(article|dc|dcterm|og|twitter)\s*:\s*(author|creator|description|published_time|title|site_name)\s*",
    re.IGNORECASE,
)
RE_META_NAME = re.compile(
    r"^\s*(?:(dc|dcterm|og|twitter|parsely|weibo:(?:article|webpage))\s*[-\.:]\s*)?"
    r"(author|creator|pub-date|description|title|site_name)\s*$",
    re.IGNORECASE,
)


def _replace_named_entity(m):
    return HTML_ESCAPE_MAP.get(m.group(1), m.group(0))


def _replace_numeric_entity(m):
    hex_val = m.group(1)
    num_str = m.group(2)
    num = int(hex_val, 16) if hex_val else int(num_str, 10)
    if num == 0 or num > 0x10FFFF or (0xD800 <= num <= 0xDFFF):
        num = 0xFFFD
    return chr(num)


# ---------------------------------------------------------------------------
# Main Readability class
# ---------------------------------------------------------------------------

class Readability:
    """
    Python port of Mozilla's Readability.js.

    Usage::

        from justhtml import JustHTML
        from readability import Readability

        doc = JustHTML(html_string, sanitize=False)
        article = Readability(doc, url="https://example.com/article").parse()
        print(article["title"])
        print(article["content"])
    """

    def __init__(
        self,
        doc,
        *,
        url: str = "",
        debug: bool = False,
        max_elems_to_parse: int = DEFAULT_MAX_ELEMS_TO_PARSE,
        nb_top_candidates: int = DEFAULT_N_TOP_CANDIDATES,
        char_threshold: int = DEFAULT_CHAR_THRESHOLD,
        classes_to_preserve: list | None = None,
        keep_classes: bool = False,
        disable_json_ld: bool = False,
        serializer: Callable | None = None,
        allowed_video_regex=None,
        link_density_modifier: float = 0.0,
    ):
        self._doc = doc
        self._base_uri = url
        self._article_title: str | None = None
        self._article_byline: str | None = None
        self._article_dir: str | None = None
        self._article_lang: str | None = None
        self._article_site_name: str | None = None
        self._attempts: list = []
        self._metadata: dict = {}

        # External score/data-table storage (keyed by id(node))
        self._candidates: dict[int, float] = {}
        self._data_tables: dict[int, bool] = {}

        # Options
        self._debug = debug
        self._max_elems_to_parse = max_elems_to_parse
        self._nb_top_candidates = nb_top_candidates
        self._char_threshold = char_threshold
        self._classes_to_preserve = list(CLASSES_TO_PRESERVE) + (classes_to_preserve or [])
        self._keep_classes = keep_classes
        self._serializer = serializer or (lambda el: get_inner_html(el))
        self._disable_json_ld = disable_json_ld
        self._allowed_video_regex = allowed_video_regex or RE_VIDEOS
        self._link_density_modifier = link_density_modifier

        # Start with all flags set
        self._flags = FLAG_STRIP_UNLIKELYS | FLAG_WEIGHT_CLASSES | FLAG_CLEAN_CONDITIONALLY

    # -----------------------------------------------------------------------
    # Score storage helpers
    # -----------------------------------------------------------------------

    def _get_content_score(self, node) -> float:
        return self._candidates.get(id(node), -1.0)

    def _set_content_score(self, node, score: float) -> None:
        self._candidates[id(node)] = score

    def _has_content_score(self, node) -> bool:
        return id(node) in self._candidates

    def _get_data_table(self, node) -> bool:
        return self._data_tables.get(id(node), False)

    def _set_data_table(self, node, value: bool) -> None:
        self._data_tables[id(node)] = value

    # -----------------------------------------------------------------------
    # Logging
    # -----------------------------------------------------------------------

    def _log(self, *args) -> None:
        if self._debug:
            import sys
            parts = []
            for a in args:
                if isinstance(a, Element):
                    cls = a.attrs.get("class", "")
                    parts.append(f"<{a.name} class='{cls}'>")
                else:
                    parts.append(str(a))
            print("Reader: (Readability)", " ".join(parts), file=sys.stderr)

    # -----------------------------------------------------------------------
    # Flag helpers
    # -----------------------------------------------------------------------

    def _flag_is_active(self, flag: int) -> bool:
        return (self._flags & flag) > 0

    def _remove_flag(self, flag: int) -> None:
        self._flags = self._flags & ~flag

    # -----------------------------------------------------------------------
    # Pure string/text helpers
    # -----------------------------------------------------------------------

    def _unescape_html_entities(self, s: str | None) -> str | None:
        if not s:
            return s
        s = re.sub(r"&(quot|amp|apos|lt|gt);", _replace_named_entity, s)
        s = re.sub(r"&#(?:x([0-9a-fA-F]+)|([0-9]+));", _replace_numeric_entity, s)
        return s

    def _is_url(self, s: str) -> bool:
        try:
            result = urllib.parse.urlparse(s)
            return all([result.scheme, result.netloc])
        except Exception:
            return False

    def _parse_int(self, s, base: int = 10) -> int:
        """Safe parseInt — tolerates trailing non-numeric chars."""
        if s is None:
            return 0
        s = str(s).strip()
        m = re.match(r"^[+-]?\d+", s)
        if not m:
            return 0
        return int(m.group(0), base)

    def _text_similarity(self, text_a: str, text_b: str) -> float:
        tokens_a = [t for t in re.split(RE_TOKENIZE, text_a.lower()) if t]
        tokens_b = [t for t in re.split(RE_TOKENIZE, text_b.lower()) if t]
        if not tokens_a or not tokens_b:
            return 0.0
        uniq_b = [t for t in tokens_b if t not in tokens_a]
        dist_b = len(" ".join(uniq_b)) / len(" ".join(tokens_b))
        return 1.0 - dist_b

    def _is_valid_byline(self, node, match_string: str) -> bool:
        rel = get_attribute(node, "rel")
        itemprop = get_attribute(node, "itemprop")
        # Use raw textContent (JS: node.textContent.trim()) to preserve internal whitespace,
        # matching JS behavior where multi-line byline containers exceed the 100-char threshold.
        byline_length = len(get_text_content(node).strip())
        return (
            (rel == "author"
             or (itemprop and "author" in itemprop)
             or RE_BYLINE.search(match_string) is not None)
            and byline_length > 0
            and byline_length < 100
        )

    # -----------------------------------------------------------------------
    # DOM query helpers (read-only)
    # -----------------------------------------------------------------------

    def _get_all_nodes_with_tag(self, node, tag_names: list) -> list:
        selector = ",".join(tag_names)
        return list(node.query(selector))

    def _get_inner_text(self, node, normalize_spaces: bool = True) -> str:
        text = node.to_text().strip()
        if normalize_spaces:
            return RE_NORMALIZE.sub(" ", text)
        return text

    def _get_char_count(self, node, s: str = ",") -> int:
        return self._get_inner_text(node).count(s)

    def _get_link_density(self, element) -> float:
        text_length = len(self._get_inner_text(element))
        if text_length == 0:
            return 0.0
        link_length = 0.0
        for link_node in element.query("a"):
            href = get_attribute(link_node, "href")
            coefficient = 0.3 if (href and RE_HASH_URL.match(href)) else 1.0
            link_length += len(self._get_inner_text(link_node)) * coefficient
        return link_length / text_length

    def _get_class_weight(self, node) -> float:
        if not self._flag_is_active(FLAG_WEIGHT_CLASSES):
            return 0.0
        weight = 0.0
        cls = get_class_name(node)
        if cls:
            if RE_NEGATIVE.search(cls):
                weight -= 25
            if RE_POSITIVE.search(cls):
                weight += 25
        node_id = get_id(node)
        if node_id:
            if RE_NEGATIVE.search(node_id):
                weight -= 25
            if RE_POSITIVE.search(node_id):
                weight += 25
        return weight

    def _get_text_density(self, node, tags: list) -> float:
        text_length = len(self._get_inner_text(node, True))
        if text_length == 0:
            return 0.0
        children_length = 0
        for child in self._get_all_nodes_with_tag(node, tags):
            children_length += len(self._get_inner_text(child, True))
        return children_length / text_length

    def _is_phrasing_content(self, node) -> bool:
        if isinstance(node, Text):
            return True
        if not isinstance(node, Element):
            return False
        tn = node.name.upper()
        if tn in PHRASING_ELEMS:
            return True
        if tn in ("A", "DEL", "INS"):
            return all(self._is_phrasing_content(c) for c in node.children)
        return False

    def _is_whitespace(self, node) -> bool:
        if isinstance(node, Text):
            return RE_WHITESPACE.match(node.text or "") is not None
        if isinstance(node, Element):
            return node.name.upper() == "BR"
        return False

    def _has_child_block_element(self, element) -> bool:
        for node in element.children:
            if isinstance(node, Element) and node.name.upper() in DIV_TO_P_ELEMS:
                return True
            if isinstance(node, Element) and self._has_child_block_element(node):
                return True
        return False

    def _has_single_tag_inside_element(self, element, tag: str) -> bool:
        elems = element_children(element)
        if len(elems) != 1 or elems[0].name.upper() != tag:
            return False
        # No text nodes with real content
        for node in element.children:
            if isinstance(node, Text) and RE_HAS_CONTENT.search(node.text or ""):
                return False
        return True

    def _is_element_without_content(self, node) -> bool:
        if not isinstance(node, Element):
            return False
        if node.to_text().strip():
            return False
        elems = element_children(node)
        if not elems:
            return True
        br_count = len(node.query("br"))
        hr_count = len(node.query("hr"))
        return len(elems) == br_count + hr_count

    def _is_probably_visible(self, node) -> bool:
        if not isinstance(node, Element):
            return True
        # Check display:none
        style_str = node.attrs.get("style") or ""
        if style_str:
            disp = get_style(node, "display")
            if disp == "none":
                return False
            vis = get_style(node, "visibility")
            if vis == "hidden":
                return False
        # Check hidden attribute
        if "hidden" in node.attrs:
            return False
        # Check aria-hidden="true" (but allow fallback-image)
        aria_hidden = node.attrs.get("aria-hidden")
        if aria_hidden == "true":
            cls = node.attrs.get("class") or ""
            if "fallback-image" not in cls:
                return False
        return True

    def _get_node_ancestors(self, node, max_depth: int = 0) -> list:
        ancestors = []
        i = 0
        while node.parent is not None:
            ancestors.append(node.parent)
            if max_depth and i + 1 == max_depth:
                break
            i += 1
            node = node.parent
        return ancestors

    def _get_next_node(self, node, ignore_self_and_kids: bool = False):
        """Depth-first traversal. Returns next node in document order."""
        if not ignore_self_and_kids and first_element_child(node):
            return first_element_child(node)
        nxt = next_element_sibling(node)
        if nxt:
            return nxt
        # Walk up
        cur = node
        while cur.parent is not None:
            cur = cur.parent
            nxt = next_element_sibling(cur)
            if nxt:
                return nxt
        return None

    def _remove_and_get_next(self, node):
        nxt = self._get_next_node(node, True)
        remove_node(node)
        return nxt

    def _has_ancestor_tag(self, node, tag_name_str: str, max_depth: int = 3,
                          filter_fn=None) -> bool:
        tag_upper = tag_name_str.upper()
        depth = 0
        cur = node
        while cur.parent is not None:
            if max_depth > 0 and depth > max_depth:
                return False
            parent = cur.parent
            if isinstance(parent, Element) and parent.name.upper() == tag_upper:
                if filter_fn is None or filter_fn(parent):
                    return True
            cur = parent
            depth += 1
        return False

    def _header_duplicates_title(self, node) -> bool:
        if not isinstance(node, Element):
            return False
        tn = node.name.upper()
        if tn not in ("H1", "H2"):
            return False
        heading = self._get_inner_text(node, False)
        return self._text_similarity(self._article_title or "", heading) > 0.75

    def _get_row_and_column_count(self, table) -> dict:
        rows = 0
        columns = 0
        for tr in table.query("tr"):
            rowspan = self._parse_int(get_attribute(tr, "rowspan") or "0")
            rows += rowspan if rowspan else 1
            cols_in_row = 0
            for td in tr.query("td"):
                parent_tr = td.parent
                # only direct td children of this tr
                if parent_tr is not tr:
                    continue
                colspan = self._parse_int(get_attribute(td, "colspan") or "0")
                cols_in_row += colspan if colspan else 1
            columns = max(columns, cols_in_row)
        return {"rows": rows, "columns": columns}

    def _next_node(self, node):
        """Skip whitespace-only text nodes; return next non-whitespace sibling."""
        nxt = node
        while (nxt is not None
               and not isinstance(nxt, Element)
               and RE_WHITESPACE.match(nxt.text or "")):
            nxt = next_sibling(nxt)
        return nxt

    def _is_single_image(self, node) -> bool:
        cur = node
        while cur is not None:
            if isinstance(cur, Element) and cur.name.upper() == "IMG":
                return True
            if not isinstance(cur, Element):
                return False
            elems = element_children(cur)
            if len(elems) != 1 or cur.to_text().strip():
                return False
            cur = elems[0]
        return False

    # -----------------------------------------------------------------------
    # DOM mutation helpers
    # -----------------------------------------------------------------------

    def _remove_nodes(self, node_list, filter_fn=None) -> None:
        """Remove nodes from their parents, optionally filtering."""
        for i in range(len(node_list) - 1, -1, -1):
            node = node_list[i]
            parent = node.parent
            if parent is not None:
                if filter_fn is None or filter_fn(node, i, node_list):
                    parent.remove_child(node)

    def _replace_node_tags(self, node_list, new_tag: str) -> None:
        for node in node_list:
            self._set_node_tag(node, new_tag)

    def _set_node_tag(self, node, tag: str):
        """Replace node with a new element of the given tag, preserving children/attrs."""
        replacement = create_element(tag)
        # Move children
        for child in list(node.children):
            node.remove_child(child)
            replacement.append_child(child)  # child already detached; safe direct call
        # Copy attributes
        for k, v in node.attrs.items():
            replacement.attrs[k] = v
        # Transfer score
        if self._has_content_score(node):
            self._set_content_score(replacement, self._get_content_score(node))
            del self._candidates[id(node)]
        # Replace in parent
        if node.parent is not None:
            replace_child(node.parent, replacement, node)
        return replacement

    def _clean_styles(self, node) -> None:
        if not isinstance(node, Element):
            return
        if node.name.lower() == "svg":
            return
        for attr in PRESENTATIONAL_ATTRIBUTES:
            node.attrs.pop(attr, None)
        if node.name.upper() in DEPRECATED_SIZE_ATTRIBUTE_ELEMS:
            node.attrs.pop("width", None)
            node.attrs.pop("height", None)
        cur = first_element_child(node)
        while cur is not None:
            self._clean_styles(cur)
            cur = next_element_sibling(cur)

    def _clean_classes(self, node) -> None:
        classes_to_preserve = self._classes_to_preserve
        cls = (get_attribute(node, "class") or "").split()
        filtered = [c for c in cls if c in classes_to_preserve]
        if filtered:
            set_attribute(node, "class", " ".join(filtered))
        else:
            remove_attribute(node, "class")
        cur = first_element_child(node)
        while cur is not None:
            self._clean_classes(cur)
            cur = next_element_sibling(cur)

    def _clean(self, node, tag: str) -> None:
        is_embed = tag in ("object", "embed", "iframe")
        nodes = self._get_all_nodes_with_tag(node, [tag])

        def should_remove(element, *_):
            if is_embed:
                for attr_val in element.attrs.values():
                    if attr_val and self._allowed_video_regex.search(attr_val):
                        return False
                if element.name.lower() == "object":
                    inner = get_inner_html(element)
                    if self._allowed_video_regex.search(inner):
                        return False
            return True

        self._remove_nodes(nodes, should_remove)

    def _clean_headers(self, node) -> None:
        heading_nodes = self._get_all_nodes_with_tag(node, ["h1", "h2"])
        self._remove_nodes(heading_nodes, lambda n, *_: self._get_class_weight(n) < 0)

    def _clean_matched_nodes(self, node, filter_fn) -> None:
        end_marker = self._get_next_node(node, True)
        nxt = self._get_next_node(node)
        while nxt is not None and nxt is not end_marker:
            match_str = get_class_name(nxt) + " " + get_id(nxt)
            if filter_fn(nxt, match_str):
                nxt = self._remove_and_get_next(nxt)
            else:
                nxt = self._get_next_node(nxt)

    def _remove_scripts(self, doc) -> None:
        self._remove_nodes(self._get_all_nodes_with_tag(doc, ["script", "noscript"]))

    def _mark_data_tables(self, root) -> None:
        for table in root.query("table"):
            role = get_attribute(table, "role")
            if role == "presentation":
                self._set_data_table(table, False)
                continue
            datatable = get_attribute(table, "datatable")
            if datatable == "0":
                self._set_data_table(table, False)
                continue
            summary = get_attribute(table, "summary")
            if summary:
                self._set_data_table(table, True)
                continue
            captions = table.query("caption")
            caption = captions[0] if captions else None
            if caption and caption.children:
                self._set_data_table(table, True)
                continue
            data_table_descendants = ["col", "colgroup", "tfoot", "thead", "th"]
            if any(table.query(t) for t in data_table_descendants):
                self._set_data_table(table, True)
                continue
            # Nested tables => layout
            nested = table.query("table")
            if nested:
                self._set_data_table(table, False)
                continue
            size_info = self._get_row_and_column_count(table)
            if size_info["columns"] == 1 or size_info["rows"] == 1:
                self._set_data_table(table, False)
                continue
            if size_info["rows"] >= 10 or size_info["columns"] > 4:
                self._set_data_table(table, True)
                continue
            self._set_data_table(table, size_info["rows"] * size_info["columns"] > 10)

    def _fix_lazy_images(self, root) -> None:
        for elem in self._get_all_nodes_with_tag(root, ["img", "picture", "figure"]):
            src = get_attribute(elem, "src") or ""
            srcset = get_attribute(elem, "srcset") or ""
            if src and RE_B64_DATA_URL.match(src):
                m = RE_B64_DATA_URL.match(src)
                if m and m.group(1) == "image/svg+xml":
                    continue
                src_could_be_removed = False
                for attr_name, attr_val in elem.attrs.items():
                    if attr_name == "src":
                        continue
                    if attr_val and re.search(r"\.(jpg|jpeg|png|webp)", attr_val, re.I):
                        src_could_be_removed = True
                        break
                if src_could_be_removed:
                    b64_starts = m.end()
                    b64_length = len(src) - b64_starts
                    if b64_length < 133:
                        remove_attribute(elem, "src")
                        src = ""

            cls_lower = (get_class_name(elem) or "").lower()
            if (src or (srcset and srcset != "null")) and "lazy" not in cls_lower:
                continue

            for attr_name, attr_val in list(elem.attrs.items()):
                if attr_name in ("src", "srcset", "alt") or not attr_val:
                    continue
                copy_to = None
                if re.search(r"\.(jpg|jpeg|png|webp)\s+\d", attr_val, re.I):
                    copy_to = "srcset"
                elif re.match(r"^\s*\S+\.(jpg|jpeg|png|webp)\S*\s*$", attr_val, re.I):
                    copy_to = "src"
                if copy_to:
                    tn = elem.name.upper()
                    if tn in ("IMG", "PICTURE"):
                        set_attribute(elem, copy_to, attr_val)
                    elif tn == "FIGURE" and not self._get_all_nodes_with_tag(elem, ["img", "picture"]):
                        img = create_element("img")
                        set_attribute(img, copy_to, attr_val)
                        append_child(elem, img)

    def _initialize_node(self, node) -> None:
        self._set_content_score(node, 0.0)
        tn = node.name.upper()
        if tn == "DIV":
            self._set_content_score(node, 5.0)
        elif tn in ("PRE", "TD", "BLOCKQUOTE"):
            self._set_content_score(node, 3.0)
        elif tn in ("ADDRESS", "OL", "UL", "DL", "DD", "DT", "LI", "FORM"):
            self._set_content_score(node, -3.0)
        elif tn in ("H1", "H2", "H3", "H4", "H5", "H6", "TH"):
            self._set_content_score(node, -5.0)
        self._set_content_score(node, self._get_content_score(node) + self._get_class_weight(node))

    def _clean_conditionally(self, node, tag: str) -> None:
        if not self._flag_is_active(FLAG_CLEAN_CONDITIONALLY):
            return
        all_nodes = self._get_all_nodes_with_tag(node, [tag])

        def should_remove(node, *_):
            is_list = tag in ("ul", "ol")
            if not is_list:
                list_length = 0
                for lst in self._get_all_nodes_with_tag(node, ["ul", "ol"]):
                    list_length += len(self._get_inner_text(lst))
                inner_text = self._get_inner_text(node)
                if inner_text:
                    is_list = list_length / len(inner_text) > 0.9

            if tag == "table" and self._get_data_table(node):
                return False
            if self._has_ancestor_tag(node, "table", -1, lambda t: self._get_data_table(t)):
                return False
            if self._has_ancestor_tag(node, "code"):
                return False
            # Keep if contains data tables
            if any(self._get_data_table(t) for t in node.query("table")):
                return False

            weight = self._get_class_weight(node)
            content_score = 0.0
            if weight + content_score < 0:
                return True

            if self._get_char_count(node, ",") < 10:
                p = len(node.query("p"))
                img = len(node.query("img"))
                li = len(node.query("li")) - 100
                input_count = len(node.query("input"))
                heading_density = self._get_text_density(node, ["h1", "h2", "h3", "h4", "h5", "h6"])
                embed_count = 0
                embeds = self._get_all_nodes_with_tag(node, ["object", "embed", "iframe"])
                for embed in embeds:
                    for attr_val in embed.attrs.values():
                        if attr_val and self._allowed_video_regex.search(attr_val):
                            return False
                    if embed.name.lower() == "object":
                        inner = get_inner_html(embed)
                        if self._allowed_video_regex.search(inner):
                            return False
                    embed_count += 1

                inner_text = self._get_inner_text(node)
                if RE_AD_WORDS.match(inner_text) or RE_LOADING_WORDS.match(inner_text):
                    return True

                content_length = len(inner_text)
                link_density = self._get_link_density(node)
                textish_tags = ["SPAN", "LI", "TD"] + list(DIV_TO_P_ELEMS)
                text_density = self._get_text_density(node, textish_tags)
                is_figure_child = self._has_ancestor_tag(node, "figure")

                errs = []
                if not is_figure_child and img > 1 and (p / img if img else 0) < 0.5:
                    errs.append("bad p/img ratio")
                if not is_list and li > p:
                    errs.append("too many li")
                if input_count > math.floor(p / 3):
                    errs.append("too many inputs")
                if (not is_list and not is_figure_child
                        and heading_density < 0.9
                        and content_length < 25
                        and (img == 0 or img > 2)
                        and link_density > 0):
                    errs.append("suspiciously short")
                if not is_list and weight < 25 and link_density > 0.2 + self._link_density_modifier:
                    errs.append("low weight linky")
                if weight >= 25 and link_density > 0.5 + self._link_density_modifier:
                    errs.append("high weight mostly links")
                if (embed_count == 1 and content_length < 75) or embed_count > 1:
                    errs.append("suspicious embed")
                if img == 0 and text_density == 0:
                    errs.append("no useful content")

                have_to_remove = bool(errs)

                if is_list and have_to_remove:
                    for child in element_children(node):
                        if len(element_children(child)) > 1:
                            return have_to_remove
                    li_count = len(node.query("li"))
                    if img == li_count:
                        return False

                return have_to_remove
            return False

        self._remove_nodes(all_nodes, should_remove)

    def _simplify_nested_elements(self, article_content) -> None:
        node = article_content
        while node is not None:
            if (node.parent is not None
                    and isinstance(node, Element)
                    and node.name.upper() in ("DIV", "SECTION")
                    and not (get_id(node) or "").startswith("readability")):
                if self._is_element_without_content(node):
                    node = self._remove_and_get_next(node)
                    continue
                elif (self._has_single_tag_inside_element(node, "DIV")
                      or self._has_single_tag_inside_element(node, "SECTION")):
                    child = element_children(node)[0]
                    for k, v in node.attrs.items():
                        if k not in child.attrs:
                            child.attrs[k] = v
                    replace_child(node.parent, child, node)
                    node = child
                    continue
            node = self._get_next_node(node)

    def _replace_brs(self, elem) -> None:
        brs = self._get_all_nodes_with_tag(elem, ["br"])
        for br in brs:
            if br.parent is None:
                continue
            nxt = next_sibling(br)
            replaced = False
            while True:
                nxt = self._next_node(nxt)
                if nxt is None or not isinstance(nxt, Element) or nxt.name.upper() != "BR":
                    break
                replaced = True
                br_sibling = next_sibling(nxt)
                remove_node(nxt)
                nxt = br_sibling

            if replaced:
                if br.parent is None:
                    continue
                p = create_element("p")
                replace_child(br.parent, p, br)

                nxt = next_sibling(p)
                while nxt is not None:
                    if isinstance(nxt, Element) and nxt.name.upper() == "BR":
                        next_elem = self._next_node(next_sibling(nxt))
                        if (next_elem is not None
                                and isinstance(next_elem, Element)
                                and next_elem.name.upper() == "BR"):
                            break
                    if not self._is_phrasing_content(nxt):
                        break
                    sibling = next_sibling(nxt)
                    append_child(p, nxt)
                    nxt = sibling

                while p.children and self._is_whitespace(p.children[-1]):
                    remove_node(p.children[-1])

                if (p.parent is not None
                        and isinstance(p.parent, Element)
                        and p.parent.name.upper() == "P"):
                    self._set_node_tag(p.parent, "DIV")

    def _unwrap_noscript_images(self, doc) -> None:
        # Remove placeholder images (no src/srcset/data-src attributes)
        imgs = list(doc.query("img"))
        for img in imgs:
            has_src_attr = False
            for attr_name, attr_val in img.attrs.items():
                if attr_name in ("src", "srcset", "data-src", "data-srcset"):
                    has_src_attr = True
                    break
                if attr_val and re.search(r"\.(jpg|jpeg|png|webp)", attr_val, re.I):
                    has_src_attr = True
                    break
            if not has_src_attr:
                remove_node(img)

        # Replace noscript > single-img with the actual img
        noscripts = list(doc.query("noscript"))
        for noscript in noscripts:
            # Get noscript inner content (stored as escaped text by justhtml)
            ns_html = noscript.to_text()
            tmp = parse_fragment(ns_html)
            if not self._is_single_image(tmp):
                continue
            prev_element = previous_element_sibling(noscript)
            if prev_element is not None and self._is_single_image(prev_element):
                prev_img = prev_element
                if prev_img.name.upper() != "IMG":
                    imgs_in_prev = prev_element.query("img")
                    prev_img = imgs_in_prev[0] if imgs_in_prev else None
                if prev_img is None:
                    continue

                imgs_in_tmp = tmp.query("img")
                new_img = imgs_in_tmp[0] if imgs_in_tmp else None
                if new_img is None:
                    continue

                for attr_name, attr_val in prev_img.attrs.items():
                    if not attr_val:
                        continue
                    if (attr_name in ("src", "srcset")
                            or re.search(r"\.(jpg|jpeg|png|webp)", attr_val, re.I)):
                        if new_img.attrs.get(attr_name) == attr_val:
                            continue
                        dest_name = attr_name
                        if dest_name in new_img.attrs:
                            dest_name = "data-old-" + dest_name
                        set_attribute(new_img, dest_name, attr_val)

                if noscript.parent is not None:
                    imgs_in_tmp2 = tmp.query("img")
                    actual_img = imgs_in_tmp2[0] if imgs_in_tmp2 else first_element_child(tmp)
                    if actual_img is not None:
                        replace_child(noscript.parent, actual_img, prev_element)
                        remove_node(noscript)

    # -----------------------------------------------------------------------
    # Article title / metadata
    # -----------------------------------------------------------------------

    def _get_article_title(self) -> str:
        doc = self._doc
        cur_title = ""
        orig_title = ""

        try:
            title_el = doc.query_one("title")
            cur_title = orig_title = (title_el.to_text().strip() if title_el else "")
        except Exception:
            pass

        title_had_hierarchical_separators = False

        def word_count(s):
            return len(s.split())

        title_separators = r"\|\-\u2013\u2014\\\/>»"
        sep_re = re.compile(r"\s[" + title_separators + r"]\s")

        if sep_re.search(cur_title):
            title_had_hierarchical_separators = bool(re.search(r"\s[\\/>»]\s", cur_title))
            all_seps = list(sep_re.finditer(orig_title))
            if all_seps:
                cur_title = orig_title[:all_seps[-1].start()]
            if word_count(cur_title) < 3:
                cur_title = re.sub(
                    r"^[^" + title_separators + r"]*[" + title_separators + r"]",
                    "",
                    orig_title,
                    flags=re.IGNORECASE,
                )
        elif ": " in cur_title:
            headings = self._get_all_nodes_with_tag(doc, ["h1", "h2"])
            trimmed = cur_title.strip()
            match = any(h.to_text().strip() == trimmed for h in headings)
            if not match:
                cur_title = orig_title[orig_title.rfind(":") + 1:]
                if word_count(cur_title) < 3:
                    cur_title = orig_title[orig_title.find(":") + 1:]
                elif word_count(orig_title[:orig_title.find(":")]) > 5:
                    cur_title = orig_title
        elif len(cur_title) > 150 or len(cur_title) < 15:
            h_ones = list(doc.query("h1"))
            if len(h_ones) == 1:
                cur_title = self._get_inner_text(h_ones[0])

        cur_title = RE_NORMALIZE.sub(" ", cur_title.strip())
        cur_word_count = word_count(cur_title)
        sep_re2 = re.compile(r"\s[" + title_separators + r"]\s", re.IGNORECASE)
        orig_without_seps = sep_re2.sub("", orig_title)
        if (cur_word_count <= 4
                and (not title_had_hierarchical_separators
                     or cur_word_count != word_count(orig_without_seps) - 1)):
            cur_title = orig_title

        return cur_title

    def _get_json_ld(self, doc) -> dict:
        scripts = self._get_all_nodes_with_tag(doc, ["script"])
        metadata = {}
        for script in scripts:
            if get_attribute(script, "type") != "application/ld+json":
                continue
            try:
                content = script.to_text()
                content = re.sub(r"^\s*<!\[CDATA\[|\]\]>\s*$", "", content)
                parsed = json.loads(content)

                if isinstance(parsed, list):
                    match = next(
                        (it for it in parsed
                         if isinstance(it, dict) and it.get("@type")
                         and RE_JSON_LD_ARTICLE_TYPES.match(str(it["@type"]))),
                        None,
                    )
                    if match is None:
                        continue
                    parsed = match

                if not isinstance(parsed, dict):
                    continue

                context = parsed.get("@context", "")
                if isinstance(context, str):
                    if not RE_SCHEMA_ORG.match(context):
                        continue
                elif isinstance(context, dict):
                    vocab = context.get("@vocab", "")
                    if not RE_SCHEMA_ORG.match(vocab):
                        continue
                else:
                    continue

                if not parsed.get("@type") and isinstance(parsed.get("@graph"), list):
                    graph_match = next(
                        (it for it in parsed["@graph"]
                         if isinstance(it, dict)
                         and RE_JSON_LD_ARTICLE_TYPES.match(str(it.get("@type", "")))),
                        None,
                    )
                    parsed = graph_match or {}

                type_val = str(parsed.get("@type", ""))
                if not type_val or not RE_JSON_LD_ARTICLE_TYPES.match(type_val):
                    continue

                meta: dict = {}
                name = parsed.get("name")
                headline = parsed.get("headline")
                if isinstance(name, str) and isinstance(headline, str) and name != headline:
                    title = self._get_article_title()
                    name_matches = self._text_similarity(name, title) > 0.75
                    headline_matches = self._text_similarity(headline, title) > 0.75
                    if headline_matches and not name_matches:
                        meta["title"] = headline
                    else:
                        meta["title"] = name
                elif isinstance(name, str):
                    meta["title"] = name.strip()
                elif isinstance(headline, str):
                    meta["title"] = headline.strip()

                author = parsed.get("author")
                if isinstance(author, dict) and isinstance(author.get("name"), str):
                    meta["byline"] = author["name"].strip()
                elif isinstance(author, list) and author:
                    names = [a["name"].strip() for a in author
                              if isinstance(a, dict) and isinstance(a.get("name"), str)]
                    if names:
                        meta["byline"] = ", ".join(names)

                desc = parsed.get("description")
                if isinstance(desc, str):
                    meta["excerpt"] = desc.strip()

                pub = parsed.get("publisher")
                if isinstance(pub, dict) and isinstance(pub.get("name"), str):
                    meta["siteName"] = pub["name"].strip()

                date = parsed.get("datePublished")
                if isinstance(date, str):
                    meta["datePublished"] = date.strip()

                metadata = meta
                break
            except Exception as e:
                self._log("JSON-LD parse error:", str(e))

        return metadata

    def _get_article_metadata(self, jsonld: dict) -> dict:
        metadata: dict = {}
        values: dict = {}

        meta_elements = list(self._doc.query("meta"))
        for element in meta_elements:
            element_name = get_attribute(element, "name")
            element_property = get_attribute(element, "property")
            content = get_attribute(element, "content")
            if not content:
                continue

            if element_property:
                matches = list(RE_META_PROPERTY.finditer(element_property))
                if matches:
                    name_key = matches[0].group(0).lower().replace(" ", "")
                    values[name_key] = content.strip()
                    element_name = None  # already processed

            if element_name and RE_META_NAME.match(element_name):
                k = element_name.lower().replace(" ", "").replace(".", ":")
                values[k] = content.strip()

        metadata["title"] = (
            jsonld.get("title")
            or values.get("dc:title")
            or values.get("dcterm:title")
            or values.get("og:title")
            or values.get("weibo:article:title")
            or values.get("weibo:webpage:title")
            or values.get("title")
            or values.get("twitter:title")
            or values.get("parsely-title")
        )
        if not metadata["title"]:
            metadata["title"] = self._get_article_title()

        article_author_val = values.get("article:author")
        article_author = (
            article_author_val
            if isinstance(article_author_val, str) and not self._is_url(article_author_val)
            else None
        )

        metadata["byline"] = (
            jsonld.get("byline")
            or values.get("dc:creator")
            or values.get("dcterm:creator")
            or values.get("author")
            or values.get("parsely-author")
            or article_author
        )

        metadata["excerpt"] = (
            jsonld.get("excerpt")
            or values.get("dc:description")
            or values.get("dcterm:description")
            or values.get("og:description")
            or values.get("weibo:article:description")
            or values.get("weibo:webpage:description")
            or values.get("description")
            or values.get("twitter:description")
        )

        metadata["siteName"] = jsonld.get("siteName") or values.get("og:site_name")

        metadata["publishedTime"] = (
            jsonld.get("datePublished")
            or values.get("article:published_time")
            or values.get("parsely-pub-date")
            or None
        )

        # Unescape HTML entities
        for key in ("title", "byline", "excerpt", "siteName", "publishedTime"):
            metadata[key] = self._unescape_html_entities(metadata.get(key))

        return metadata

    # -----------------------------------------------------------------------
    # Document preparation
    # -----------------------------------------------------------------------

    def _prep_document(self) -> None:
        doc = self._doc
        # Remove all style tags
        self._remove_nodes(self._get_all_nodes_with_tag(doc, ["style"]))
        body = doc.query_one("body")
        if body is not None:
            self._replace_brs(body)
        self._replace_node_tags(self._get_all_nodes_with_tag(doc, ["font"]), "SPAN")

    def _prep_article(self, article_content) -> None:
        self._clean_styles(article_content)
        self._mark_data_tables(article_content)
        self._fix_lazy_images(article_content)
        self._clean_conditionally(article_content, "form")
        self._clean_conditionally(article_content, "fieldset")
        self._clean(article_content, "object")
        self._clean(article_content, "embed")
        self._clean(article_content, "footer")
        self._clean(article_content, "link")
        self._clean(article_content, "aside")

        share_threshold = DEFAULT_CHAR_THRESHOLD
        for top_candidate in element_children(article_content):
            self._clean_matched_nodes(
                top_candidate,
                lambda node, match_str: (
                    RE_SHARE_ELEMENTS.search(match_str) is not None
                    and len(node.to_text()) < share_threshold
                ),
            )

        self._clean(article_content, "iframe")
        self._clean(article_content, "input")
        self._clean(article_content, "textarea")
        self._clean(article_content, "select")
        self._clean(article_content, "button")
        self._clean_headers(article_content)

        self._clean_conditionally(article_content, "table")
        self._clean_conditionally(article_content, "ul")
        self._clean_conditionally(article_content, "div")

        # Replace H1 with H2
        self._replace_node_tags(self._get_all_nodes_with_tag(article_content, ["h1"]), "h2")

        # Remove empty paragraphs
        def is_empty_para(para, *_):
            content_elems = self._get_all_nodes_with_tag(para, ["img", "embed", "object", "iframe"])
            return len(content_elems) == 0 and not self._get_inner_text(para, False)

        self._remove_nodes(self._get_all_nodes_with_tag(article_content, ["p"]), is_empty_para)

        # Remove BR before P
        for br in self._get_all_nodes_with_tag(article_content, ["br"]):
            nxt = self._next_node(next_sibling(br))
            if nxt is not None and isinstance(nxt, Element) and nxt.name.upper() == "P":
                remove_node(br)

        # Remove single-cell tables
        for table in list(self._get_all_nodes_with_tag(article_content, ["table"])):
            if table.parent is None:
                continue
            tbody = table
            if self._has_single_tag_inside_element(table, "TBODY"):
                tbody = first_element_child(table)
            if tbody is None:
                continue
            if self._has_single_tag_inside_element(tbody, "TR"):
                row = first_element_child(tbody)
                if row is None:
                    continue
                if self._has_single_tag_inside_element(row, "TD"):
                    cell = first_element_child(row)
                    if cell is None:
                        continue
                    new_tag = "P" if all(self._is_phrasing_content(c) for c in cell.children) else "DIV"
                    cell = self._set_node_tag(cell, new_tag)
                    if table.parent is not None:
                        replace_child(table.parent, cell, table)

    # -----------------------------------------------------------------------
    # URI fixing
    # -----------------------------------------------------------------------

    def _fix_relative_uris(self, article_content) -> None:
        base_uri = self._base_uri

        def to_absolute(uri: str) -> str:
            if not uri:
                return uri
            if uri.startswith("#"):
                return uri
            try:
                return urllib.parse.urljoin(base_uri, uri)
            except Exception:
                return uri

        links = self._get_all_nodes_with_tag(article_content, ["a"])
        for link in links:
            href = get_attribute(link, "href")
            if href:
                if href.startswith("javascript:"):
                    if len(link.children) == 1 and isinstance(link.children[0], Text):
                        text_node = create_text_node(link.to_text())
                        if link.parent is not None:
                            replace_child(link.parent, text_node, link)
                    else:
                        container = create_element("span")
                        for child in list(link.children):
                            link.remove_child(child)
                            container.append_child(child)  # child already detached
                        if link.parent is not None:
                            replace_child(link.parent, container, link)
                else:
                    set_attribute(link, "href", to_absolute(href))

        medias = self._get_all_nodes_with_tag(
            article_content, ["img", "picture", "figure", "video", "audio", "source"]
        )
        for media in medias:
            src = get_attribute(media, "src")
            poster = get_attribute(media, "poster")
            srcset = get_attribute(media, "srcset")

            if src:
                set_attribute(media, "src", to_absolute(src))
            if poster:
                set_attribute(media, "poster", to_absolute(poster))
            if srcset:
                def replace_srcset_url(m):
                    return to_absolute(m.group(1)) + (m.group(2) or "") + m.group(3)
                new_srcset = RE_SRCSET_URL.sub(replace_srcset_url, srcset)
                set_attribute(media, "srcset", new_srcset)

    def _post_process_content(self, article_content) -> None:
        self._fix_relative_uris(article_content)
        self._simplify_nested_elements(article_content)
        if not self._keep_classes:
            self._clean_classes(article_content)

    # -----------------------------------------------------------------------
    # Main article-grabbing algorithm
    # -----------------------------------------------------------------------

    def _grab_article(self, page=None):
        doc = self._doc
        is_paging = page is not None
        if page is None:
            page = doc.query_one("body")

        if page is None:
            self._log("No body found in document. Abort.")
            return None

        page_cache_html = get_inner_html(page)

        while True:
            self._log("Starting grabArticle loop")
            strip_unlikely = self._flag_is_active(FLAG_STRIP_UNLIKELYS)

            elements_to_score = []
            node = doc.query_one("html")
            if node is None:
                return None

            should_remove_title_header = True

            while node is not None:
                tn = node.name.upper() if is_element(node) else ""

                if tn == "HTML":
                    self._article_lang = get_attribute(node, "lang")

                match_string = get_class_name(node) + " " + get_id(node)

                if not self._is_probably_visible(node):
                    self._log("Removing hidden node -", match_string)
                    node = self._remove_and_get_next(node)
                    continue

                if (get_attribute(node, "aria-modal") == "true"
                        and get_attribute(node, "role") == "dialog"):
                    node = self._remove_and_get_next(node)
                    continue

                if (not self._article_byline
                        and not self._metadata.get("byline")
                        and self._is_valid_byline(node, match_string)):
                    end_marker = self._get_next_node(node, True)
                    nxt = self._get_next_node(node)
                    item_prop_name_node = None
                    while nxt is not None and nxt is not end_marker:
                        itemprop = get_attribute(nxt, "itemprop") or ""
                        if "name" in itemprop:
                            item_prop_name_node = nxt
                            break
                        nxt = self._get_next_node(nxt)
                    byline_node = item_prop_name_node if item_prop_name_node is not None else node
                    # Use raw textContent like JS (textContent.trim()), not normalized
                    self._article_byline = get_text_content(byline_node).strip()
                    node = self._remove_and_get_next(node)
                    continue

                if should_remove_title_header and self._header_duplicates_title(node):
                    should_remove_title_header = False
                    node = self._remove_and_get_next(node)
                    continue

                if strip_unlikely:
                    if (RE_UNLIKELY_CANDIDATES.search(match_string)
                            and not RE_OK_MAYBE_CANDIDATE.search(match_string)
                            and not self._has_ancestor_tag(node, "table")
                            and not self._has_ancestor_tag(node, "code")
                            and tn not in ("BODY", "A")):
                        self._log("Removing unlikely candidate -", match_string)
                        node = self._remove_and_get_next(node)
                        continue

                    role = get_attribute(node, "role") or ""
                    if role in UNLIKELY_ROLES:
                        node = self._remove_and_get_next(node)
                        continue

                if (tn in ("DIV", "SECTION", "HEADER", "H1", "H2", "H3", "H4", "H5", "H6")
                        and self._is_element_without_content(node)):
                    node = self._remove_and_get_next(node)
                    continue

                if tn in DEFAULT_TAGS_TO_SCORE:
                    elements_to_score.append(node)

                if tn == "DIV":
                    # Put phrasing content into paragraphs
                    child_node = first_child(node)
                    while child_node is not None:
                        next_sib = next_sibling(child_node)
                        if self._is_phrasing_content(child_node):
                            # Collect consecutive phrasing content
                            fragment_nodes = []
                            cur = child_node
                            while cur is not None and self._is_phrasing_content(cur):
                                next_sib = next_sibling(cur)
                                fragment_nodes.append(cur)
                                cur = next_sib
                            next_sib = cur  # first non-phrasing node

                            # Trim whitespace
                            while fragment_nodes and self._is_whitespace(fragment_nodes[0]):
                                fragment_nodes.pop(0)
                            while fragment_nodes and self._is_whitespace(fragment_nodes[-1]):
                                fragment_nodes.pop()

                            if fragment_nodes:
                                p = create_element("p")
                                # Insert before next non-phrasing node
                                if next_sib is not None and next_sib.parent is node:
                                    insert_before(node, p, next_sib)
                                else:
                                    node.append_child(p)
                                for fn in fragment_nodes:
                                    if fn.parent is node:
                                        node.remove_child(fn)
                                    p.append_child(fn)  # fn already detached

                            child_node = next_sib
                            continue

                        child_node = next_sib

                    if (self._has_single_tag_inside_element(node, "P")
                            and self._get_link_density(node) < 0.25):
                        elems = element_children(node)
                        new_node = elems[0]
                        if node.parent is not None:
                            replace_child(node.parent, new_node, node)
                        node = new_node
                        elements_to_score.append(node)
                    elif not self._has_child_block_element(node):
                        node = self._set_node_tag(node, "P")
                        elements_to_score.append(node)

                node = self._get_next_node(node)

            # Score elements
            candidates = []
            for element_to_score in elements_to_score:
                if element_to_score.parent is None:
                    continue
                if not isinstance(element_to_score.parent, Element):
                    continue

                inner_text = self._get_inner_text(element_to_score)
                if len(inner_text) < 25:
                    continue

                ancestors = self._get_node_ancestors(element_to_score, 5)
                if not ancestors:
                    continue

                content_score = 0.0
                content_score += 1
                content_score += len(RE_COMMAS.split(inner_text))
                content_score += min(math.floor(len(inner_text) / 100), 3)

                for level, ancestor in enumerate(ancestors):
                    if not isinstance(ancestor, Element):
                        continue
                    if ancestor.parent is None:
                        continue
                    if not isinstance(ancestor.parent, Element):
                        continue

                    if not self._has_content_score(ancestor):
                        self._initialize_node(ancestor)
                        candidates.append(ancestor)

                    score_divider = 1 if level == 0 else (2 if level == 1 else level * 3)

                    current = self._get_content_score(ancestor)
                    self._set_content_score(ancestor, current + content_score / score_divider)

            # Find top candidates
            top_candidates = []
            for candidate in candidates:
                candidate_score = (
                    self._get_content_score(candidate)
                    * (1 - self._get_link_density(candidate))
                )
                self._set_content_score(candidate, candidate_score)

                for t in range(self._nb_top_candidates):
                    if t >= len(top_candidates):
                        top_candidates.append(candidate)
                        break
                    a_top = top_candidates[t]
                    if candidate_score > self._get_content_score(a_top):
                        top_candidates.insert(t, candidate)
                        if len(top_candidates) > self._nb_top_candidates:
                            top_candidates.pop()
                        break

            top_candidate = top_candidates[0] if top_candidates else None
            needed_to_create_top_candidate = False

            if (top_candidate is None
                    or (isinstance(top_candidate, Element)
                        and top_candidate.name.upper() == "BODY")):
                top_candidate = create_element("div")
                needed_to_create_top_candidate = True
                for child in list(page.children):
                    page.remove_child(child)
                    top_candidate.append_child(child)  # child already detached
                append_child(page, top_candidate)
                self._initialize_node(top_candidate)
            else:
                # Try to find a better ancestor
                alternative_ancestors = []
                for i in range(1, len(top_candidates)):
                    tc_score = self._get_content_score(top_candidates[i])
                    top_score = self._get_content_score(top_candidate)
                    if top_score > 0 and tc_score / top_score >= 0.75:
                        alternative_ancestors.append(self._get_node_ancestors(top_candidates[i]))

                if len(alternative_ancestors) >= MINIMUM_TOP_CANDIDATES:
                    parent_of_top = top_candidate.parent
                    while (parent_of_top is not None
                           and isinstance(parent_of_top, Element)
                           and parent_of_top.name.upper() != "BODY"):
                        count = sum(
                            1 for anc_list in alternative_ancestors
                            if any(a is parent_of_top for a in anc_list)
                        )
                        if count >= MINIMUM_TOP_CANDIDATES:
                            top_candidate = parent_of_top
                            break
                        parent_of_top = parent_of_top.parent

                if not self._has_content_score(top_candidate):
                    self._initialize_node(top_candidate)

                # Walk up while score improves
                parent_of_top = top_candidate.parent
                last_score = self._get_content_score(top_candidate)
                score_threshold = last_score / 3
                while (parent_of_top is not None
                       and isinstance(parent_of_top, Element)
                       and parent_of_top.name.upper() != "BODY"):
                    if not self._has_content_score(parent_of_top):
                        parent_of_top = parent_of_top.parent
                        continue
                    parent_score = self._get_content_score(parent_of_top)
                    if parent_score < score_threshold:
                        break
                    if parent_score > last_score:
                        top_candidate = parent_of_top
                        break
                    last_score = parent_score
                    parent_of_top = parent_of_top.parent

                # If top candidate is only child, use parent
                parent_of_top = top_candidate.parent
                while (parent_of_top is not None
                       and isinstance(parent_of_top, Element)
                       and parent_of_top.name.upper() != "BODY"
                       and len(element_children(parent_of_top)) == 1):
                    top_candidate = parent_of_top
                    parent_of_top = top_candidate.parent

                if not self._has_content_score(top_candidate):
                    self._initialize_node(top_candidate)

            # Build article content from top candidate and siblings
            article_content = create_element("div")
            if is_paging:
                set_attribute(article_content, "id", "readability-content")

            sibling_score_threshold = max(10.0, self._get_content_score(top_candidate) * 0.2)
            parent_of_top = top_candidate.parent

            s = 0
            while True:
                siblings = element_children(parent_of_top) if parent_of_top else []
                if s >= len(siblings):
                    break
                sibling = siblings[s]
                append = False

                if sibling is top_candidate:
                    append = True
                else:
                    content_bonus = 0.0
                    sibling_cls = get_class_name(sibling)
                    top_cls = get_class_name(top_candidate)
                    if sibling_cls and sibling_cls == top_cls:
                        content_bonus += self._get_content_score(top_candidate) * 0.2

                    if (self._has_content_score(sibling)
                            and self._get_content_score(sibling) + content_bonus >= sibling_score_threshold):
                        append = True
                    elif sibling.name.upper() == "P":
                        link_density = self._get_link_density(sibling)
                        node_content = self._get_inner_text(sibling)
                        node_length = len(node_content)
                        if node_length > 80 and link_density < 0.25:
                            append = True
                        elif (node_length < 80 and node_length > 0
                              and link_density == 0
                              and re.search(r"\.\s", node_content)):
                            append = True

                if append:
                    if sibling.name.upper() not in ALTER_TO_DIV_EXCEPTIONS:
                        sibling = self._set_node_tag(sibling, "DIV")
                    append_child(article_content, sibling)
                    # Don't increment s — sibling was removed from siblings
                else:
                    s += 1

            self._prep_article(article_content)

            if needed_to_create_top_candidate:
                set_attribute(top_candidate, "id", "readability-page-1")
                set_attribute(top_candidate, "class", "page")
            else:
                div = create_element("div")
                set_attribute(div, "id", "readability-page-1")
                set_attribute(div, "class", "page")
                for child in list(article_content.children):
                    article_content.remove_child(child)
                    div.append_child(child)  # child already detached
                article_content.append_child(div)  # div is fresh

            text_length = len(self._get_inner_text(article_content, True))
            parse_successful = text_length >= self._char_threshold

            if not parse_successful:
                set_inner_html(page, page_cache_html)
                self._candidates = {}
                self._data_tables = {}

                self._attempts.append({
                    "articleContent": article_content,
                    "textLength": text_length,
                })

                if self._flag_is_active(FLAG_STRIP_UNLIKELYS):
                    self._remove_flag(FLAG_STRIP_UNLIKELYS)
                elif self._flag_is_active(FLAG_WEIGHT_CLASSES):
                    self._remove_flag(FLAG_WEIGHT_CLASSES)
                elif self._flag_is_active(FLAG_CLEAN_CONDITIONALLY):
                    self._remove_flag(FLAG_CLEAN_CONDITIONALLY)
                else:
                    self._attempts.sort(key=lambda a: a["textLength"], reverse=True)
                    if not self._attempts[0]["textLength"]:
                        return None
                    article_content = self._attempts[0]["articleContent"]
                    parse_successful = True

            if parse_successful:
                # Find text direction from ancestors
                ancestors = [parent_of_top, top_candidate] + self._get_node_ancestors(parent_of_top)
                for ancestor in ancestors:
                    if not is_element(ancestor):
                        continue
                    article_dir = get_attribute(ancestor, "dir")
                    if article_dir:
                        self._article_dir = article_dir
                        break
                return article_content

    # -----------------------------------------------------------------------
    # Public API
    # -----------------------------------------------------------------------

    def parse(self) -> dict | None:
        """
        Run readability and return a dict with title, byline, content, etc.
        Returns None if no content could be extracted.
        """
        if self._max_elems_to_parse > 0:
            num_tags = len(list(self._doc.query("*")))
            if num_tags > self._max_elems_to_parse:
                raise ValueError(
                    f"Aborting parsing document; {num_tags} elements found"
                )

        self._unwrap_noscript_images(self._doc)

        json_ld = {} if self._disable_json_ld else self._get_json_ld(self._doc)

        self._remove_scripts(self._doc)
        self._prep_document()

        metadata = self._get_article_metadata(json_ld)
        self._metadata = metadata
        self._article_title = metadata.get("title") or ""

        article_content = self._grab_article()
        if article_content is None:
            return None

        self._post_process_content(article_content)

        if not metadata.get("excerpt"):
            paragraphs = list(article_content.query("p"))
            if paragraphs:
                # JS: paragraphs[0].textContent.trim() — raw, no whitespace normalization
                metadata["excerpt"] = get_text_content(paragraphs[0]).strip()

        text_content = article_content.to_text()
        return {
            "title": self._article_title,
            "byline": metadata.get("byline") or self._article_byline,
            "dir": self._article_dir,
            "lang": self._article_lang,
            "content": self._serializer(article_content),
            "textContent": text_content,
            "length": len(text_content),
            "excerpt": metadata.get("excerpt"),
            "siteName": metadata.get("siteName") or self._article_site_name,
            "publishedTime": metadata.get("publishedTime"),
        }
