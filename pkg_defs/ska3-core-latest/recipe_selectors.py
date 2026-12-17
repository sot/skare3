"""
Evaluate conda-build ``# [selector]`` comments in a recipe, for a given platform.

Used by solve_latest.py and install_from_meta.py. It needs only the standard library, so it
works in an environment without conda-build.
"""

import re

# conda-build selector variables for each platform
SELECTORS = {
    "linux-64": {"linux": True, "linux64": True, "unix": True, "x86_64": True},
    "osx-arm64": {"osx": True, "arm64": True, "unix": True},
    "win-64": {"win": True, "win64": True, "x86_64": True},
}
SELECTOR_NAMES = ["linux", "linux64", "osx", "osx64", "arm64", "unix", "win", "win64", "x86_64"]


def select_lines(text, subdir, warnings):
    """Keep the lines of a recipe that apply to a platform (conda-build ``# [selector]``).

    A requirement written as ``- name [selector]`` (``#`` missing) is a recipe error: it is
    treated as a selector and reported.
    """
    namespace = {name: False for name in SELECTOR_NAMES}
    namespace.update(SELECTORS[subdir])
    lines = []
    for line in text.splitlines():
        selector = re.search(r"#\s*\[([^\]]+)\]\s*$", line)
        if not selector:
            selector = re.search(r"^\s*-\s*\S+\s+\[([^\]]+)\]\s*$", line)
            if selector:
                warnings.add(f"selector without '#': `{line.strip()}`")
        if selector:
            if not eval(selector.group(1), {}, namespace):
                continue
            line = line[: selector.start(1) - 1].rstrip(" #[")
        lines.append(line)
    return "\n".join(lines)
