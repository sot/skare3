#!/usr/bin/env python
"""
Dispatch builds of all Ska packages in the given meta-packages into one conda channel.

This is used for major updates, when every package is rebuilt for a new Python version. It
triggers the ``build-package`` workflow in sot/skare3 once per package, using the versions pinned
in the meta-package recipes. ska_helpers and testr are built first because other packages need
them at build time. Packages already in the output channel are skipped.

Dispatching needs a GitHub token with write access to sot/skare3 in GITHUB_API_TOKEN
(skare3_tools ignores GITHUB_TOKEN). Example::

    export GITHUB_API_TOKEN=$(gh auth token)
    python build_all_packages.py --channel claudius --skare3-branch 2027.0-branch --dry-run
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

import yaml
from skare3_tools import github, packages

PKG_DEFS = Path(__file__).parent / "pkg_defs"
CONDA_URL = "https://ska:{password}@cxc.cfa.harvard.edu/mta/ASPECT/ska3-conda/{channel}"
SUBDIRS = ["noarch", "linux-64", "osx-arm64", "win-64"]

# these are needed to build other packages, so they go first
BOOTSTRAP_PACKAGES = ["ska_helpers", "testr"]

# meta-packages are built by the release workflow, not here
META_PACKAGES = ["ska3-core", "ska3-flight", "ska3-aca", "ska3-matlab", "ska3-perl"]


def get_parser():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--channel", required=True, help="ska3-conda channel (in and out)")
    parser.add_argument("--skare3-branch", required=True, help="skare3 branch with the recipes")
    parser.add_argument("--python", default="3.14", help="Python version (default=3.14)")
    parser.add_argument("--numpy", default="2.5", help="numpy version (default=2.5)")
    parser.add_argument(
        "--meta",
        action="append",
        help="meta-package whose run requirements are built. Can be repeated. "
        "If a package appears twice, the later meta-package wins "
        "(default: ska3-flight-latest, ska3-flight, ska3-aca). ska3-flight-latest adds the "
        "packages ska3-flight installs only as dependencies (e.g. ska_parsecm).",
    )
    parser.add_argument(
        "--package", action="append", default=[], help="build only these packages"
    )
    parser.add_argument(
        "--extra",
        action="append",
        default=[],
        metavar="NAME==VERSION",
        help="also build this package, which is not in the meta-packages (e.g. sherpa==4.19.0)",
    )
    parser.add_argument(
        "--bootstrap-only",
        action="store_true",
        help=f"build only {', '.join(BOOTSTRAP_PACKAGES)}",
    )
    parser.add_argument(
        "--skip-bootstrap",
        action="store_true",
        help=f"do not build {', '.join(BOOTSTRAP_PACKAGES)}",
    )
    parser.add_argument("--dry-run", action="store_true", help="only print what would be done")
    return parser


def get_recipe_name(name):
    """Name of the pkg_defs directory of a package (e.g. quaternion -> Quaternion).

    Conda package names are lower case but some recipe directories are not, and the directory
    name is what the build workflow needs (Linux file systems are case-sensitive). The names come
    from git, because on a case-insensitive file system the checkout can differ in case.
    """
    cmd = ["git", "ls-tree", "--name-only", "HEAD", "pkg_defs/"]
    output = subprocess.run(cmd, cwd=PKG_DEFS.parent, capture_output=True, text=True, check=True)
    recipes = {Path(line).name.lower(): Path(line).name for line in output.stdout.split()}
    return recipes.get(name.lower())


def is_arch_specific(name):
    """A recipe without ``noarch: python`` is built on every platform."""
    meta = (PKG_DEFS / get_recipe_name(name) / "meta.yaml").read_text()
    return "noarch: python" not in meta


def get_repositories():
    """dict of package name -> repository ("owner/name")."""
    return {p["package"]: p["repository"] for p in packages.get_package_list() if p["package"]}


def get_tag(repository, version):
    """Git tag of a version, which can have a "v" prefix (e.g. backstop_history v3.2.1)."""
    if repository is None:
        return version
    releases = packages.get_repository_info(repository)["release_info"]
    for release in releases:
        tag = release.get("release_tag", "")
        if tag.lstrip("vV") == version:
            return tag
    return version


def get_pinned_packages(meta_packages, repositories):
    """Ska packages in the run requirements of the given meta-packages, with their versions.

    Unpinned requirements (the non-FSDS packages in ska3-aca) get the repository's last tag.

    :return: dict of package name -> version
    """
    pinned = {}
    for meta_package in meta_packages:
        with open(PKG_DEFS / meta_package / "meta.yaml") as fh:
            meta = yaml.safe_load(fh)
        for requirement in meta["requirements"]["run"]:
            name, _, version = [s.strip() for s in requirement.partition("==")]
            if name in META_PACKAGES:
                continue
            if name not in repositories or get_recipe_name(name) is None:
                print(f"WARNING: {name} has no recipe in pkg_defs, skipping")
                continue
            if not version:
                if not repositories[name]:
                    print(f"WARNING: {name} is not pinned and has no repository, skipping")
                    continue
                version = get_latest_release(repositories[name]).lstrip("vV")
            pinned[name] = version
    return pinned


def get_latest_release(repository):
    """Tag of the latest release of a repository ("owner/name")."""
    tag = packages.get_repository_info(repository)["last_tag"]
    if not tag:
        # the data store does not have every repository
        tag = github.Repository(repository).releases(latest=True)["tag_name"]
    return tag


def get_channel_contents(channel):
    """Set of (name, version) available in a ska3-conda channel, across all subdirs."""
    url = CONDA_URL.format(password=os.environ["CONDA_PASSWORD"], channel=channel)
    contents = set()
    for subdir in SUBDIRS:
        cmd = ["conda", "search", "--override-channels", "-c", url, "--subdir", subdir, "--json"]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            # conda search returns an error when the subdir is empty
            continue
        for name, builds in json.loads(proc.stdout).items():
            contents.update((name, b["version"]) for b in builds)
    return contents


# Defaults of the build-package workflow (build_package.yml on master). GitHub accepts at most
# 10 properties in a dispatch payload, so properties equal to the default are left out.
PAYLOAD_DEFAULTS = {
    "arch": False,
    "install_ska_helpers": True,
    "upload": False,
    "with_conda_forge": False,
    "python_version": "3.13",
    "numpy_version": "2.3",
    "channel_in": "test",
    "channel_out": "test",
    "skare3_branch": "master",
}
MAX_PAYLOAD_PROPERTIES = 10


def get_payload(name, version, args, install_ska_helpers=True):
    payload = {
        "package": name,
        "tag": version,
        "arch": is_arch_specific(name),
        "upload": True,
        "with_conda_forge": True,
        "python_version": args.python,
        "numpy_version": args.numpy,
        "channel_in": args.channel,
        "channel_out": args.channel,
        "skare3_branch": args.skare3_branch,
        "install_ska_helpers": install_ska_helpers and name not in BOOTSTRAP_PACKAGES,
    }
    payload = {
        key: value
        for key, value in payload.items()
        if key not in PAYLOAD_DEFAULTS or value != PAYLOAD_DEFAULTS[key]
    }
    if len(payload) > MAX_PAYLOAD_PROPERTIES:
        # Only packages built without ska_helpers get here (ska_helpers, testr, sherpa).
        # They have no Ska dependencies, so the build environment can come from the default
        # input channel.
        del payload["channel_in"]
    return payload


def dispatch_build(repo, name, version, args, install_ska_helpers=True):
    payload = get_payload(name, version, args, install_ska_helpers)
    if args.dry_run:
        print(f"  would dispatch: {payload}")
        return
    response = repo.dispatch_event(event_type="build-package", client_payload=payload)
    if response and "message" in response:
        raise RuntimeError(f"dispatch of {name} {version} failed: {response['message']}")


def main():
    args = get_parser().parse_args()
    if "CONDA_PASSWORD" not in os.environ:
        sys.exit("CONDA_PASSWORD environment variable is not defined")
    if not args.dry_run and "GITHUB_API_TOKEN" not in os.environ:
        sys.exit("GITHUB_API_TOKEN environment variable is not defined")

    repositories = get_repositories()
    pinned = get_pinned_packages(args.meta or ["ska3-flight-latest", "ska3-flight", "ska3-aca"], repositories)
    extras = dict(extra.split("==") for extra in args.extra)
    pinned.update(extras)
    if args.package:
        pinned = {name: pinned[name] for name in args.package}
    if args.bootstrap_only:
        pinned = {name: pinned[name] for name in BOOTSTRAP_PACKAGES if name in pinned}
    if args.skip_bootstrap:
        pinned = {name: pinned[name] for name in pinned if name not in BOOTSTRAP_PACKAGES}

    order = [name for name in BOOTSTRAP_PACKAGES if name in pinned]
    order += sorted(name for name in pinned if name not in BOOTSTRAP_PACKAGES)

    existing = get_channel_contents(args.channel)
    repo = github.Repository("sot/skare3")

    status = {}
    for name in order:
        version = pinned[name]
        if (name, version) in existing:
            status[name] = "in channel"
            continue
        recipe = get_recipe_name(name)
        tag = get_tag(repositories.get(name), version)
        print(f"{recipe} {tag}")
        # packages given with --extra are not Ska packages and do not need ska_helpers/testr
        dispatch_build(repo, recipe, tag, args, install_ska_helpers=name not in extras)
        status[name] = "would dispatch" if args.dry_run else "dispatched"

    print()
    print(f"{'package':30s} {'version':15s} {'arch':5s} status")
    for name in order:
        arch = "yes" if is_arch_specific(name) else "no"
        print(f"{name:30s} {pinned[name]:15s} {arch:5s} {status[name]}")

    bootstrap_pending = [
        n for n in BOOTSTRAP_PACKAGES if status.get(n) in ("dispatched", "would dispatch")
    ]
    if bootstrap_pending and len(order) > len(bootstrap_pending):
        print(
            f"\nNOTE: {', '.join(bootstrap_pending)} not yet in the channel. Other builds that "
            "need them will fail; consider --bootstrap-only first, then --skip-bootstrap."
        )


if __name__ == "__main__":
    main()
