"""
DOM helper utilities bridging justhtml's API with the JavaScript DOM API
patterns used throughout Readability.js.
"""

from justhtml import Element, Node, Text


# ---------------------------------------------------------------------------
# Node-type helpers
# ---------------------------------------------------------------------------

def _is_element_or_root(node) -> bool:
    """True for Element instances or the root bare Node (the <html> element).

    justhtml represents the root <html> element as a bare Node instance (not Element).
    type(node) is Node distinguishes the root html from Comment/Document/etc. subclasses.
    We also guard attrs is not None to exclude the !doctype Node (attrs=None).
    """
    return isinstance(node, Element) or (type(node) is Node and node.attrs is not None)


def is_element(node) -> bool:
    """True for any element-like node (Element subclass or bare Node like root html)."""
    return _is_element_or_root(node)


def node_name(node) -> str:
    """Return JS-style nodeName: uppercase tag for elements, '#text' for text."""
    if isinstance(node, Element):
        return node.name.upper()
    return "#text"


# ---------------------------------------------------------------------------
# Traversal helpers – element-only variants
# ---------------------------------------------------------------------------

def element_children(node) -> list:
    """JS: node.children — only Element-like nodes (includes bare Node for html/body)."""
    return [c for c in node.children if _is_element_or_root(c)]


def first_element_child(node):
    """JS: node.firstElementChild."""
    for c in node.children:
        if _is_element_or_root(c):
            return c
    return None


def last_element_child(node):
    """JS: node.lastElementChild."""
    for c in reversed(node.children):
        if _is_element_or_root(c):
            return c
    return None


def _sibling_index(node) -> int:
    """Return index of node in parent.children, -1 if no parent."""
    parent = node.parent
    if parent is None:
        return -1
    try:
        return parent.children.index(node)
    except ValueError:
        return -1


def next_sibling(node):
    """JS: node.nextSibling — any node type."""
    parent = node.parent
    if parent is None:
        return None
    idx = _sibling_index(node)
    if idx == -1:
        return None
    nxt = idx + 1
    return parent.children[nxt] if nxt < len(parent.children) else None


def previous_sibling(node):
    """JS: node.previousSibling — any node type."""
    parent = node.parent
    if parent is None:
        return None
    idx = _sibling_index(node)
    if idx <= 0:
        return None
    return parent.children[idx - 1]


def next_element_sibling(node):
    """JS: node.nextElementSibling."""
    parent = node.parent
    if parent is None:
        return None
    idx = _sibling_index(node)
    if idx == -1:
        return None
    for i in range(idx + 1, len(parent.children)):
        c = parent.children[i]
        if _is_element_or_root(c):
            return c
    return None


def previous_element_sibling(node):
    """JS: node.previousElementSibling."""
    parent = node.parent
    if parent is None:
        return None
    idx = _sibling_index(node)
    if idx == -1:
        return None
    for i in range(idx - 1, -1, -1):
        c = parent.children[i]
        if _is_element_or_root(c):
            return c
    return None


def first_child(node):
    """JS: node.firstChild — any node type."""
    return node.children[0] if node.children else None


def last_child(node):
    """JS: node.lastChild — any node type."""
    return node.children[-1] if node.children else None


# ---------------------------------------------------------------------------
# Mutation helpers
# ---------------------------------------------------------------------------

def remove_node(node) -> None:
    """JS: node.remove() / node.parentNode.removeChild(node)."""
    parent = node.parent
    if parent is not None:
        parent.remove_child(node)


def append_child(parent, child) -> None:
    """JS: parent.appendChild(child) — detaches child from old parent first.

    justhtml's native append_child does NOT detach from the old parent,
    so nodes would appear in two places. This wrapper fixes that.
    """
    old_parent = child.parent
    if old_parent is not None:
        old_parent.remove_child(child)
    parent.append_child(child)


def insert_before(parent, new_node, ref_node) -> None:
    """JS: parent.insertBefore(new_node, ref_node).
    If ref_node is None, appends to parent. Always detaches new_node first."""
    old_parent = new_node.parent
    if old_parent is not None:
        old_parent.remove_child(new_node)
    if ref_node is None:
        parent.append_child(new_node)
    else:
        parent.insert_before(new_node, ref_node)


def replace_child(parent, new_node, old_node) -> None:
    """JS: parent.replaceChild(new_node, old_node). Detaches new_node first."""
    old_parent = new_node.parent
    if old_parent is not None:
        old_parent.remove_child(new_node)
    parent.replace_child(new_node, old_node)


def get_text_content(node) -> str:
    """JS: node.textContent — raw concatenation of all text nodes, no whitespace normalization."""
    if isinstance(node, Text):
        return node.text or ""
    return "".join(get_text_content(c) for c in getattr(node, "children", []) or [])


def get_inner_html(node) -> str:
    """JS: node.innerHTML (read). Returns concatenated HTML of all children."""
    import html as _html_mod
    parts = []
    for c in node.children:
        if isinstance(c, Text):
            parts.append(_html_mod.escape(c.text or "", quote=False))
        else:
            parts.append(c.to_html())
    return "".join(parts)


def set_inner_html(node, html: str) -> None:
    """JS: node.innerHTML = html. Replaces all children with parsed fragment."""
    from justhtml import JustHTML  # avoid circular at module level
    # Remove existing children
    for c in list(node.children):
        node.remove_child(c)
    if not html:
        return
    # Parse the HTML fragment
    frag = JustHTML(html, sanitize=False)
    body = frag.query_one("body")
    src = body if body is not None else frag.root
    for c in list(src.children):
        src.remove_child(c)
        node.append_child(c)


# ---------------------------------------------------------------------------
# Creation helpers
# ---------------------------------------------------------------------------

def create_element(tag: str) -> Element:
    """JS: document.createElement(tag)."""
    return Element(tag.lower(), {}, None)


def create_text_node(text: str) -> Text:
    """JS: document.createTextNode(text)."""
    return Text(text)


def parse_fragment(html: str) -> Element:
    """Parse an HTML fragment, return a div containing the parsed children."""
    from justhtml import JustHTML
    frag = JustHTML(html, sanitize=False)
    body = frag.query_one("body")
    src = body if body is not None else frag.root
    wrapper = create_element("div")
    for c in list(src.children):
        src.remove_child(c)
        wrapper.append_child(c)
    return wrapper


# ---------------------------------------------------------------------------
# Attribute helpers
# ---------------------------------------------------------------------------

def get_class_name(node) -> str:
    """JS: node.className."""
    if _is_element_or_root(node):
        return node.attrs.get("class") or ""
    return ""


def get_id(node) -> str:
    """JS: node.id."""
    if _is_element_or_root(node):
        return node.attrs.get("id") or ""
    return ""


def get_attribute(node, name: str) -> str | None:
    """JS: node.getAttribute(name)."""
    if _is_element_or_root(node):
        return node.attrs.get(name)
    return None


def set_attribute(node, name: str, value: str) -> None:
    """JS: node.setAttribute(name, value)."""
    if _is_element_or_root(node):
        node.attrs[name] = value


def remove_attribute(node, name: str) -> None:
    """JS: node.removeAttribute(name)."""
    if _is_element_or_root(node):
        node.attrs.pop(name, None)


# ---------------------------------------------------------------------------
# Style helpers
# ---------------------------------------------------------------------------

import re as _re

_STYLE_PROP_RE = _re.compile(r'(?:^|;)\s*([a-zA-Z-]+)\s*:\s*([^;]*)', _re.I)


def _parse_style(style_str: str) -> dict:
    """Parse a CSS style string into a property→value dict."""
    result = {}
    for m in _STYLE_PROP_RE.finditer(style_str):
        result[m.group(1).lower()] = m.group(2).strip()
    return result


def get_style(node, prop: str) -> str:
    """JS: node.style.<prop>. Returns empty string if not set."""
    if not _is_element_or_root(node):
        return ""
    style_str = node.attrs.get("style") or ""
    return _parse_style(style_str).get(prop.lower(), "")
