# ska3 2027 major update (claudius): step log

Every action taken for the 2027 major update (Python 3.14), in order: who, where, and the exact
command. This log is the raw material for the procedure documentation.

- Target: Python 3.14, latest stable numpy 2.5.x, latest conda-forge core packages.
- Scratch branch: `2027.0-branch` (squashed into `2027.1-branch` at the end).
- Channels: `claudius` (target), `claudius-external` (core packages), `claudius-perl` (perl).
- Platforms: linux-64, osx-arm64, win-64 (osx-64 dropped).

## Phase 0: setup

### 2026-12-15: create the claudius channel (Javier, kady, user `kadi`)

Created `/proj/sot/ska/www/ASPECT/ska3-conda/claudius` and indexed it with the conda from
ska3-flight (commands reconstructed; confirm the exact ones):

```
mkdir /proj/sot/ska/www/ASPECT/ska3-conda/claudius
conda index /proj/sot/ska/www/ASPECT/ska3-conda/claudius
```

### 2026-12-15: mirror claudius to icxc (Javier, user `aca` crontab)

```
* * * * * rsync --insecure-links --delete -a /proj/sot/ska/www/ASPECT/ska3-conda/claudius/ /proj/sot/ska/www/ASPECT_ICXC/ska3-conda/claudius/
```

Remove this entry when the update is finished.

### 2026-12-15: create 2027.0-branch (local skare3 clone)

```
git fetch origin
git switch -c 2027.0-branch origin/master --no-track
```

Branched from `b5708bd` (merge of 2026.16).

## Phase 1: workflows and recipes

### Which workflow edits take effect where

- `repository_dispatch` workflows (`build_package.yml`, `conda_meta.yml`,
  `conda_meta_incremental.yml`) always run the file on **master**. `build_package.yml` also calls
  `package_build.yml@master` and `package_upload.yml@master`. On the scratch branch, editing them
  does nothing. Python/numpy versions go in the dispatch payload, and recipes/scripts come from the
  payload's `skare3_branch`. Fixes to `conda_meta.yml` have to go to master (as in 2026.0).
- `build_release.yml` runs on a release event from the **tagged commit**, so the branch's version
  is used when tagging `2027.0rcN`.
- Changing defaults in master's `package_build.yml`/`build_package.yml` (python 3.14, numpy 2.5,
  no osx-64) would affect every package build now. Do it when 2027.1 merges.

### 2026-12-15: branch edits (2027.0-branch)

- `build_release.yml`: build env python 3.14; input and output channel `test` → `claudius`;
  osx-64 (`macos-15-intel`) dropped from the matrix and artifacts; regression-test job disabled
  with `if: false`.
- `ska_builder.py`: default `--python 3.14`, `--numpy 2.5`.
- `pkg_defs/ska3-core-latest/base_environment.yml`: `python=3.14`.
- `pkg_defs/ska3-core-latest/meta.yaml`, `pkg_defs/ska3-flight-latest/meta.yaml`: version 2027.0.
