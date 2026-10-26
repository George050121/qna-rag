"""Check shared semantic colors, including badges/hover backgrounds (WCAG AA).

This checks the token combinations used by primitives, not every rendered page
or all accessibility requirements. Disabled controls/decorative separators are
outside the text/component thresholds. Run from any directory; no dependencies.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKGROUNDS = ("canvas", "surface", "surface-muted")
TEXT = ("primary", "secondary", "muted", "accent", "danger", "success", "warning", "ai")


def luminance(color: tuple[float, ...]) -> float:
    channels = [value / 255 for value in color]
    linear = [
        v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in channels
    ]
    return sum(
        value * weight for value, weight in zip(linear, (0.2126, 0.7152, 0.0722))
    )


def contrast(first: tuple[float, ...], second: tuple[float, ...]) -> float:
    low, high = sorted((luminance(first), luminance(second)))
    return (high + 0.05) / (low + 0.05)


def audit() -> None:
    sources = [
        (ROOT / f"frontend/{app}/src/index.css").read_text()
        for app in ("student", "staff", "admin")
    ]
    failures = []
    for theme in ("light", "dark"):
        block = re.search(rf"\[data-theme='{theme}'\]\s*\{{(.*?)\}}", sources[0], re.S)
        assert block, f"Missing {theme} theme"
        tokens = {
            key: tuple(float(value) for value in values.split())
            for key, values in re.findall(r"--([\w-]+):\s*([\d ]+);", block[1])
        }
        for app, source in zip(("student", "staff", "admin"), sources):
            other_block = re.search(
                rf"\[data-theme='{theme}'\]\s*\{{(.*?)\}}", source, re.S
            )
            assert other_block, f"Missing {app} {theme} theme"
            other = {
                key: tuple(float(value) for value in values.split())
                for key, values in re.findall(
                    r"--([\w-]+):\s*([\d ]+);", other_block[1]
                )
            }
            # Admin has no AI posts and intentionally omits the AI-only token.
            expected = {
                key: value
                for key, value in tokens.items()
                if key != "ai" or app != "admin"
            }
            if other != expected:
                raise SystemExit(f"Shared {app} {theme} tokens differ")
        checks = []
        for background in BACKGROUNDS:
            for foreground in TEXT:
                checks.append(
                    (
                        f"{foreground}/{background}",
                        contrast(tokens[foreground], tokens[background]),
                        4.5,
                    )
                )
            for foreground in ("accent", "success", "warning", "ai"):
                blend = tuple(
                    0.15 * fg + 0.85 * bg
                    for fg, bg in zip(tokens[foreground], tokens[background])
                )
                checks.append(
                    (
                        f"{foreground} badge/{background}",
                        contrast(tokens[foreground], blend),
                        4.5,
                    )
                )
            for foreground in ("line", "accent", "danger"):
                checks.append(
                    (
                        f"{foreground} component/focus/{background}",
                        contrast(tokens[foreground], tokens[background]),
                        3.0,
                    )
                )
        for variant in ("accent", "danger"):
            for background in (variant, f"{variant}-hover"):
                checks.append(
                    (
                        f"{variant}-fg/{background}",
                        contrast(tokens[f"{variant}-fg"], tokens[background]),
                        4.5,
                    )
                )
        for label, value, required in checks:
            if value < required:
                failures.append(f"{theme}: {label} = {value:.3f}, requires {required}")
        text_min = min(value for _, value, required in checks if required == 4.5)
        component_min = min(value for _, value, required in checks if required == 3.0)
        print(
            f"{theme}: {len(checks)} pairs; text/badge minimum {text_min:.3f}:1; component/focus minimum {component_min:.3f}:1"
        )
    if failures:
        raise SystemExit("\n".join(failures))
    print(
        "PASS: all three apps share tokens; checked text >=4.5 and components/focus >=3.0"
    )


if __name__ == "__main__":
    audit()
