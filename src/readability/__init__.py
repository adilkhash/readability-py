"""
readability — Python port of Mozilla's Readability.js.

Usage::

    from justhtml import JustHTML
    from readability import Readability, is_probably_readerable

    doc = JustHTML(html_string, sanitize=False)
    if is_probably_readerable(doc):
        article = Readability(doc, url="https://example.com/article").parse()
        print(article["title"])
        print(article["content"])
"""

from ._readability import Readability
from ._readerable import is_probably_readerable

__all__ = ["Readability", "is_probably_readerable"]
