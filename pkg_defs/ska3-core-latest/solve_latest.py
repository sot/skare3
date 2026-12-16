#!/usr/bin/env python
"""
Solve ska3-core-latest + ska3-flight-latest locally, for each platform, and report blockers.

The solve uses conda's own solver (``conda create --dry-run --json``), with the Ska channel first
and conda-forge second, strict channel priority, and virtual packages set from pins.yaml. It
needs only repodata, so all platforms are solved from one machine.

Output, in --out-dir:

- ``ska3-flight-<os>.json``: the solved package list, in the format of ``conda list --json``,
  ready for combine_arch_meta.py and conda_fetch.py (os is ubuntu, macos or windows, as in the
  conda_meta.yml workflow).
- ``report.md``: for each platform, the conda-forge packages that the solve holds below their
  latest version, and what holds them back. A blocker that involves a Ska package can be fixed
  in that package; a blocker that involves only core packages usually means an outdated entry
  in ska3-core-latest. With --drop-one, also what moves up when each ska3-core-latest entry is
  removed.

Run it with a python that has conda installed (e.g. the base environment of miniforge).
Requires the CONDA_PASSWORD environment variable.
"""

import argparse
import concurrent.futures
import json
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from conda.api import SubdirData
from conda.models.channel import Channel
from conda.models.match_spec import MatchSpec
from conda.models.version import VersionOrder

PKG_DEFS = Path(__file__).resolve().parent.parent
CORE_LATEST = PKG_DEFS / "ska3-core-latest"
FLIGHT_LATEST = PKG_DEFS / "ska3-flight-latest"
SKA_CONDA_URL = "https://ska:{password}@cxc.cfa.harvard.edu/mta/ASPECT/ska3-conda/{channel}"

SUBDIRS = ["linux-64", "osx-arm64", "win-64"]
# names used in the conda_meta.yml workflow artifacts
OS_NAMES = {"linux-64": "ubuntu", "osx-arm64": "macos", "win-64": "windows"}

# conda-build selector variables for each platform
SELECTORS = {
    "linux-64": {"linux": True, "linux64": True, "unix": True, "x86_64": True},
    "osx-arm64": {"osx": True, "arm64": True, "unix": True},
    "win-64": {"win": True, "win64": True, "x86_64": True},
}
SELECTOR_NAMES = ["linux", "linux64", "osx", "osx64", "arm64", "unix", "win", "win64", "x86_64"]

PRERELEASE = re.compile(r"(a|b|rc|dev|alpha|beta|pre)\d*$|(a|b|rc|dev)\d+", re.IGNORECASE)
TREE_LINE = re.compile(r"^[\s│├└─]*([A-Za-z0-9_.\-]+)[\s\[]")


def get_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", default="claudius", help="Ska conda channel (default=claudius)")
    parser.add_argument(
        "--subdir", action="append", default=[], help=f"platforms to solve (default={SUBDIRS})"
    )
    parser.add_argument("--out-dir", default="solve_latest", type=Path, help="output directory")
    parser.add_argument("--pins", default=CORE_LATEST / "pins.yaml", type=Path)
    parser.add_argument("--no-blockers", action="store_true", help="only solve, no report")
    parser.add_argument(
        "--drop-one", action="store_true", help="re-solve without each ska3-core-latest entry"
    )
    parser.add_argument("--jobs", default=2, type=int, help="solves run in parallel")
    return parser


@dataclass
class Solution:
    ok: bool
    packages: list = field(default_factory=list)
    message: str = ""

    def versions(self):
        return {p["name"]: p["version"] for p in self.packages}


@dataclass
class Solver:
    """Runs dry-run solves for one platform."""

    subdir: str
    channel_url: str
    virtual_packages: dict

    def solve(self, specs):
        env = os.environ.copy()
        env["CONDA_SUBDIR"] = self.subdir
        env["CONDA_OVERRIDE_CUDA"] = ""
        for name, version in self.virtual_packages.items():
            env[f"CONDA_OVERRIDE_{name.lstrip('_').upper()}"] = version
        with tempfile.TemporaryDirectory() as tmp:
            cmd = [
                "conda", "create", "--dry-run", "--json", "--yes",
                "--prefix", str(Path(tmp) / "env"),
                "--override-channels", "-c", self.channel_url, "-c", "conda-forge",
                "--strict-channel-priority",
                *specs,
            ]  # fmt: skip
            proc = subprocess.run(cmd, capture_output=True, text=True, env=env, check=False)
        try:
            result = json.loads(proc.stdout)
        except json.JSONDecodeError:
            return Solution(ok=False, message=hide_password(proc.stdout + proc.stderr))
        if not result.get("success"):
            return Solution(ok=False, message=hide_password(result.get("message", str(result))))
        packages = result["actions"]["LINK"]
        for package in packages:
            package["base_url"] = hide_password(package["base_url"])
        return Solution(ok=True, packages=packages)


def hide_password(text):
    return re.sub(r"//ska:[^@]*@", "//", text)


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


def get_run_requirements(meta_yaml, subdir, warnings):
    meta = yaml.safe_load(select_lines(meta_yaml.read_text(), subdir, warnings))
    return [str(r) for r in meta["requirements"]["run"]]


def get_specs(subdir, pins, warnings):
    """All specs of the solve: the conda_meta.yml base environment, ska3-core-latest,
    ska3-flight-latest and the pins."""
    base_env = yaml.safe_load((CORE_LATEST / "base_environment.yml").read_text())
    specs = [f"python {pins['python']}.*"]
    specs += [s for s in base_env["dependencies"] if MatchSpec(s).name != "python"]
    specs += get_run_requirements(CORE_LATEST / "meta.yaml", subdir, warnings)
    specs += get_run_requirements(FLIGHT_LATEST / "meta.yaml", subdir, warnings)
    specs += [pin["spec"] for pin in pins.get("pins", [])]
    # the same package can be listed more than once
    return list(dict.fromkeys(specs))


def get_latest_versions(subdir, names, python, virtual_packages):
    """Latest stable conda-forge version of each package that can be installed on a platform
    with the given python and virtual packages."""
    records = []
    for sd in [subdir, "noarch"]:
        subdir_data = SubdirData(Channel(f"conda-forge/{sd}"))
        for name in names:
            records += subdir_data.query(name)
    latest = {}
    for record in records:
        if PRERELEASE.search(record.version) or not is_compatible(
            record, python, virtual_packages
        ):
            continue
        version = VersionOrder(record.version)
        if record.name not in latest or version > latest[record.name]:
            latest[record.name] = version
    return {name: str(version) for name, version in latest.items()}


def is_compatible(record, python, virtual_packages):
    for dep in record.depends:
        spec = MatchSpec(dep)
        if spec.name == "python_abi":
            if spec.version and not spec.version.match(python):
                return False
            if spec.get_raw_value("build") and spec.get_raw_value("build").endswith("t"):
                return False  # free-threading builds
        elif spec.name == "python" and spec.version and not spec.version.match(f"{python}.0"):
            return False
        elif spec.name in virtual_packages and spec.version:
            if not spec.version.match(virtual_packages[spec.name]):
                return False
    return True


def names_in_message(message):
    """Package names in libmamba's conflict explanation tree."""
    names = set()
    for line in message.splitlines():
        match = TREE_LINE.match(line)
        if match:
            names.add(match.group(1))
    return names


@dataclass
class Blocker:
    name: str
    solved: str
    latest: str
    solution: Solution
    involved: set = field(default_factory=set)


def find_blockers(solver, specs, solution, latest, ska_names, jobs):
    """Re-solve with ``name >=latest`` for each conda-forge package held back."""
    held = [
        p
        for p in solution.packages
        if not p["channel"].endswith(solver.channel_url.rsplit("/", 1)[-1])
        and p["name"] in latest
        and VersionOrder(p["version"]) < VersionOrder(latest[p["name"]])
    ]

    def check(package):
        name = package["name"]
        result = solver.solve(specs + [f"{name} >={latest[name]}"])
        involved = names_in_message(result.message) & ska_names if not result.ok else set()
        return Blocker(name, package["version"], latest[name], result, involved)

    with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
        return list(pool.map(check, held))


def drop_one(solver, specs, solution, core_names, jobs):
    """For each ska3-core-latest entry, what moves up if it is removed."""
    before = solution.versions()

    def check(name):
        result = solver.solve([s for s in specs if MatchSpec(s).name != name])
        if not result.ok:
            return name, None
        after = result.versions()
        moved = {
            n: (before[n], v)
            for n, v in after.items()
            if n in before and VersionOrder(v) > VersionOrder(before[n])
        }
        return name, moved

    with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
        return dict(pool.map(check, sorted(core_names)))


def solve_subdir(subdir, args, pins, channel_url):
    warnings = set()
    virtual_packages = pins["virtual_packages"].get(subdir) or {}
    solver = Solver(subdir, channel_url, virtual_packages)
    specs = get_specs(subdir, pins, warnings)
    solution = solver.solve(specs)
    result = {"subdir": subdir, "specs": specs, "solution": solution, "warnings": warnings}
    if not solution.ok:
        return result

    out_file = args.out_dir / f"ska3-flight-{OS_NAMES[subdir]}.json"
    out_file.write_text(json.dumps(solution.packages, indent=2))

    channel_name = args.channel
    for name, reason in pins.get("from_ska_channel", {}).items():
        package = [p for p in solution.packages if p["name"] == name]
        if package and not package[0]["channel"].endswith(channel_name):
            warnings.add(f"{name} comes from {package[0]['channel']} ({reason})")

    ska_names = {p["name"] for p in solution.packages if p["channel"].endswith(channel_name)}
    if not args.no_blockers:
        others = [p["name"] for p in solution.packages if p["name"] not in ska_names]
        latest = get_latest_versions(subdir, others, pins["python"], virtual_packages)
        result["blockers"] = find_blockers(
            solver, specs, solution, latest, ska_names, args.jobs
        )
    if args.drop_one:
        core_names = {
            MatchSpec(s).name
            for s in get_run_requirements(CORE_LATEST / "meta.yaml", subdir, set())
        }
        result["drop_one"] = drop_one(solver, specs, solution, core_names, args.jobs)
    return result


def write_report(results, out_file):
    lines = ["# ska3-core-latest solve", ""]
    for result in results:
        subdir, solution = result["subdir"], result["solution"]
        lines += [f"## {subdir}", ""]
        lines += [f"- warning: {w}" for w in sorted(result["warnings"])]
        if not solution.ok:
            lines += ["", "**Solve failed:**", "", "```", solution.message.strip(), "```", ""]
            continue
        lines += [f"- solved: {len(solution.packages)} packages", ""]
        blockers = result.get("blockers", [])
        if blockers:
            lines += held_back_table(blockers) + [""]
            for blocker in blockers:
                if not blocker.solution.ok:
                    lines += [f"### {subdir}: {blocker.name} >={blocker.latest}", "", "```"]
                    lines += [blocker.solution.message.strip(), "```", ""]
        moved = result.get("drop_one")
        if moved:
            lines += [f"### {subdir}: removing one ska3-core-latest entry", ""]
            for name, changes in moved.items():
                if changes is None:
                    lines.append(f"- {name}: solve fails without it")
                elif changes:
                    up = ", ".join(f"{n} {a} -> {b}" for n, (a, b) in sorted(changes.items()))
                    lines.append(f"- {name}: {up}")
            lines.append("")
    out_file.write_text("\n".join(lines))


def held_back_table(blockers):
    lines = [
        "| package | solved | latest | can update | Ska packages in conflict |",
        "|---|---|---|---|---|",
    ]
    for b in sorted(blockers, key=lambda b: (b.solution.ok, b.name)):
        can = "yes (solver preference)" if b.solution.ok else "no"
        involved = ", ".join(sorted(b.involved))
        lines.append(f"| {b.name} | {b.solved} | {b.latest} | {can} | {involved} |")
    return lines


def main():
    args = get_parser().parse_args()
    if "CONDA_PASSWORD" not in os.environ:
        raise SystemExit("CONDA_PASSWORD environment variable is not defined")
    pins = yaml.safe_load(args.pins.read_text())
    channel_url = SKA_CONDA_URL.format(password=os.environ["CONDA_PASSWORD"], channel=args.channel)
    args.out_dir.mkdir(parents=True, exist_ok=True)

    subdirs = args.subdir or SUBDIRS
    with concurrent.futures.ThreadPoolExecutor(len(subdirs)) as pool:
        results = list(pool.map(lambda s: solve_subdir(s, args, pins, channel_url), subdirs))

    write_report(results, args.out_dir / "report.md")
    for result in results:
        solution = result["solution"]
        status = f"{len(solution.packages)} packages" if solution.ok else "FAILED"
        held = result.get("blockers", [])
        blocked = [b for b in held if not b.solution.ok]
        print(
            f"{result['subdir']:10s} {status:15s} held back: {len(held)} "
            f"(blocked: {len(blocked)})"
        )
    print(f"report: {args.out_dir / 'report.md'}")


if __name__ == "__main__":
    main()
