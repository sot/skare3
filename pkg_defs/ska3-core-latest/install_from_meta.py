#!/usr/bin/env python
"""
Install exactly the packages pinned in pkg_defs/ska3-core/meta.yaml and
pkg_defs/ska3-flight/meta.yaml into the current conda environment.

Those pins come from the local solve (solve_latest.py and combine_arch_meta.py). The
conda_meta.yml workflow uses this script to check that the same set installs on each platform.
The Ska channel comes first and conda-forge second, with strict channel priority, as in the
local solve.

Requires the CONDA_PASSWORD environment variable.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import yaml
from recipe_selectors import select_lines

PKG_DEFS = Path(__file__).resolve().parent.parent
META_PACKAGES = ["ska3-core", "ska3-flight"]
SKA_CONDA_URL = "https://ska:{password}@cxc.cfa.harvard.edu/mta/ASPECT/ska3-conda/{channel}"


def get_parser():
    parser = argparse.ArgumentParser(
        description="Install the packages pinned in ska3-core and ska3-flight"
    )
    parser.add_argument("--ska-channel", required=True, help="Ska channel, e.g. claudius")
    parser.add_argument("--dry-run", action="store_true", help="Solve only, do not install")
    parser.add_argument(
        "--subdir", help="Platform to install for (default: the platform of this conda)"
    )
    return parser


def get_conda():
    # the conda executable, not the shell function or conda.bat, which subprocess cannot run
    # on Windows
    return os.environ.get("CONDA_EXE", "conda")


def get_subdir():
    info = json.loads(subprocess.check_output([get_conda(), "info", "--json"]))
    return info["platform"]


def get_specs(subdir):
    """The pinned run requirements of the meta-packages, without the meta-packages themselves."""
    warnings = set()
    specs = []
    for name in META_PACKAGES:
        text = (PKG_DEFS / name / "meta.yaml").read_text()
        meta = yaml.safe_load(select_lines(text, subdir, warnings))
        specs += [
            re.sub(r"\s+", "", str(spec))
            for spec in meta["requirements"]["run"]
            if str(spec).split()[0] not in META_PACKAGES
        ]
    for warning in warnings:
        print(f"WARNING: {warning}")
    return specs


def main():
    args = get_parser().parse_args()
    subdir = args.subdir or get_subdir()
    specs = get_specs(subdir)
    channel = SKA_CONDA_URL.format(password=os.environ["CONDA_PASSWORD"], channel=args.ska_channel)
    cmd = [get_conda(), "install", "--yes", "--prefix", sys.prefix, "--override-channels"]
    cmd += ["-c", channel, "-c", "conda-forge"]
    cmd += ["--strict-channel-priority"]
    if args.dry_run:
        cmd += ["--dry-run"]
    print(
        f"Installing {len(specs)} packages for {subdir} into {sys.prefix},"
        f" from {args.ska_channel} and conda-forge"
    )
    env = dict(os.environ, CONDA_SUBDIR=subdir) if args.subdir else None
    subprocess.run(cmd + specs, check=True, env=env)


if __name__ == "__main__":
    main()
