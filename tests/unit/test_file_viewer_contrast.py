"""Contrast checks for text in the real generated Markdown citation viewer."""

import re

import pytest

from app.routers.files import _markdown_viewer


def _ratio(first, second):
    def luminance(color):
        channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        linear = [
            v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
            for v in channels
        ]
        return sum(v * w for v, w in zip(linear, (0.2126, 0.7152, 0.0722)))

    low, high = sorted((luminance(first), luminance(second)))
    return (high + 0.05) / (low + 0.05)


def viewer_text_contrasts(page, theme):
    style = re.search(r"<style>(.*?)</style>", page, re.S)[1]
    # The media rule overrides the light defaults only for a dark preference.
    palette = style if theme == "dark" else style.split("@media", 1)[0]
    colors = dict(re.findall(r"--(\w+):\s*(#[0-9a-fA-F]{6})", palette))
    # Otherwise the highlighted gutter inherits the ordinary muted line color.
    override = re.search(r"tr\.hit\s+td\.n\s*\{\s*color:\s*var\(--(\w+)\)", style)
    selected_number = colors[override[1] if override else "muted"]
    return {
        "body": _ratio(colors["fg"], colors["bg"]),
        "line_number": _ratio(colors["muted"], colors["bg"]),
        "highlighted_body": _ratio(colors["fg"], colors["hit"]),
        "highlighted_line_number": _ratio(selected_number, colors["hit"]),
    }


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_viewer_body_and_line_numbers_meet_aa(theme):
    page = _markdown_viewer("instructions.md", "first line\nsecond line", "1-1")
    assert 'id="L1" class="hit"' in page
    for role, ratio in viewer_text_contrasts(page, theme).items():
        assert ratio >= 4.5, f"{theme} {role}: {ratio:.3f}:1 is below 4.5:1"
