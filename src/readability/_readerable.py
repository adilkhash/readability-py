"""
Python port of Mozilla's Readability-readerable.js

Determines whether a document is likely to contain readable article content.
"""

import math
import re
from justhtml import Element

from ._dom_utils import get_class_name, get_id, get_attribute, get_style, is_element

# NOTE: These two regexps are kept in sync with Readability.js REGEXPS.
UNLIKELY_CANDIDATES = re.compile(
    r"-ad-|ai2html|banner|breadcrumbs|combx|comment|community|cover-wrap|disqus|"
    r"extra|footer|gdpr|header|legends|menu|related|remark|replies|rss|shoutbox|"
    r"sidebar|skyscraper|social|sponsor|supplemental|ad-break|agegate|pagination|"
    r"pager|popup|yom-remote",
    re.IGNORECASE,
)
OK_MAYBE_CANDIDATE = re.compile(
    r"and|article|body|column|content|main|mathjax|shadow",
    re.IGNORECASE,
)


def _is_node_visible(node) -> bool:
    """Default visibility checker — mirrors isNodeVisible in JS."""
    if not isinstance(node, Element):
        return True
    # Check inline style display:none
    style = node.attrs.get("style") or ""
    if "display" in style:
        if get_style(node, "display") == "none":
            return False
    # Check hidden attribute
    if "hidden" in node.attrs:
        return False
    # Check aria-hidden="true" (but allow fallback-image class)
    aria_hidden = node.attrs.get("aria-hidden")
    if aria_hidden == "true":
        cls = node.attrs.get("class") or ""
        if "fallback-image" not in cls:
            return False
    return True


def is_probably_readerable(
    doc,
    *,
    min_content_length: int = 140,
    min_score: float = 20.0,
    visibility_checker=None,
) -> bool:
    """
    Decide whether the document is likely to contain readable article content.

    Parameters
    ----------
    doc:
        A JustHTML document object.
    min_content_length:
        Minimum node text length to be considered (default 140).
    min_score:
        Minimum cumulative score to return True (default 20).
    visibility_checker:
        Optional callable(node) -> bool. Defaults to checking CSS display,
        hidden attribute, and aria-hidden.
    """
    if visibility_checker is None:
        visibility_checker = _is_node_visible

    # Gather candidate nodes: p, pre, article
    nodes = list(doc.query("p, pre, article"))

    # Also include div parents of <br> elements
    br_nodes = doc.query("div > br")
    if br_nodes:
        node_set = list(nodes)
        node_ids = {id(n) for n in node_set}
        for br in br_nodes:
            parent = br.parent
            if parent is not None and id(parent) not in node_ids:
                node_set.append(parent)
                node_ids.add(id(parent))
        nodes = node_set

    score = 0.0
    for node in nodes:
        if not visibility_checker(node):
            continue

        match_string = (node.attrs.get("class") or "") + " " + (node.attrs.get("id") or "")
        if UNLIKELY_CANDIDATES.search(match_string) and not OK_MAYBE_CANDIDATE.search(match_string):
            continue

        # Skip <p> elements inside <li> elements
        if node.name.lower() == "p":
            parent = node.parent
            while parent is not None:
                if isinstance(parent, Element) and parent.name.lower() == "li":
                    break
                parent = parent.parent
            else:
                parent = None
            if parent is not None:
                continue

        text_content_length = len(node.to_text().strip())
        if text_content_length < min_content_length:
            continue

        score += math.sqrt(text_content_length - min_content_length)

        if score > min_score:
            return True

    return False
