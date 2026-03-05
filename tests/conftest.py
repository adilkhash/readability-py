"""
pytest configuration: load the 130 JS test fixtures from the JS repo.
"""
import json
import pathlib

import pytest

FIXTURES_ROOT = pathlib.Path("C:/projects/readability/test/test-pages")


def get_test_pages():
    pages = []
    for d in sorted(FIXTURES_ROOT.iterdir()):
        if not d.is_dir():
            continue
        source_path = d / "source.html"
        expected_html_path = d / "expected.html"
        expected_meta_path = d / "expected-metadata.json"
        if not (source_path.exists() and expected_html_path.exists() and expected_meta_path.exists()):
            continue
        pages.append({
            "dir": d.name,
            "source": source_path.read_text(encoding="utf-8"),
            "expected_content": expected_html_path.read_text(encoding="utf-8"),
            "expected_metadata": json.loads(expected_meta_path.read_text(encoding="utf-8")),
        })
    return pages


TEST_PAGES = get_test_pages()


def pytest_generate_tests(metafunc):
    if "test_page" in metafunc.fixturenames:
        metafunc.parametrize(
            "test_page",
            TEST_PAGES,
            ids=[p["dir"] for p in TEST_PAGES],
        )
