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

## Phase 2: build Ska packages into claudius

### sherpa

conda-forge's `sherpa` is the particle-physics event generator, not CXC Sherpa, and the official
channel (https://cxc.cfa.harvard.edu/conda/sherpa) has 4.19.0 only up to py3.13. We build CXC
sherpa 4.19.0 ourselves. Since 4.19 sherpa builds with meson-python, so `pkg_defs/sherpa` follows
upstream's `recipes/conda`: host gets pip, meson, meson-python, pkg-config, fftw; build.sh uses
`pip install --no-build-isolation --no-deps` and removes the `wcs*.h` headers; import tests added.
Default meson options build sherpa's own group/stk/region/wcssubs and no XSPEC, so no CIAO
dependencies.

Local test build on osx-arm64 (the conda_build_config sysroot `/opt/MacOSX11.0.sdk` is overridden
with the local SDK):

```
printf 'CONDA_BUILD_SYSROOT:\n  - %s\n' "$(xcrun --show-sdk-path)" > local_sysroot.yaml
SKA_PKG_VERSION=4.19.0 conda-build pkg_defs/sherpa --python 3.14 --numpy 2.5 \
  -m pkg_defs/sherpa/conda_build_config.yaml -m local_sysroot.yaml \
  --override-channels -c conda-forge --output-folder out --no-anaconda-upload
```

### build_all_packages.py

Dispatches `build-package` for every Ska package in ska3-flight and ska3-aca. Versions are pinned
in the meta-packages; unpinned non-FSDS packages get their latest release. ska_helpers and testr
go first, and packages already in the channel are skipped:

```
python build_all_packages.py --channel claudius --skare3-branch 2027.0-branch --dry-run
python build_all_packages.py --channel claudius --skare3-branch 2027.0-branch --bootstrap-only
# once ska_helpers and testr are in claudius:
python build_all_packages.py --channel claudius --skare3-branch 2027.0-branch --skip-bootstrap
```

`install_ska_helpers` is false only for ska_helpers and testr themselves. Last year's script had
it the other way round.

2026-12-15 result: `sherpa-4.19.0-py314h5410ce1_0.conda` (osx-arm64) built and passed its tests:
imports of stk, group and sherpa.astro.ui, and `sherpa_smoke` (6 of 7 skipped because the optional
extras are not installed). Depends: fftw, libcxx, numpy >=2.5.5,<3, pytest, python 3.14,
setuptools, six. No CIAO or HEP packages.

### 2026-12-16: first dispatches

The first attempt silently did nothing, for two reasons:
- skare3_tools ignores `GITHUB_TOKEN` and needs `GITHUB_API_TOKEN`. It does not raise on HTTP
  errors, so `dispatch_event` returned an error dict that nobody looked at.
- GitHub now rejects `repository_dispatch` payloads with more than 10 top-level properties
  (422). Last year's payload had 11.

`build_all_packages.py` now leaves out properties equal to the `build_package.yml` defaults.
When a payload still has more than 10 (ska_helpers/testr/sherpa, built with
`install_ska_helpers: false`), it also leaves out `channel_in`, so the build env comes from
`test`. Those packages have no Ska dependencies. The script raises when a dispatch fails, and
`--extra NAME==VERSION` builds packages outside the meta-packages.

```
export GITHUB_API_TOKEN=$(gh auth token)
python build_all_packages.py --channel claudius --skare3-branch 2027.0-branch --bootstrap-only
python build_all_packages.py --channel claudius --skare3-branch 2027.0-branch --package sherpa --extra sherpa==4.19.0
```

Follow-up for master after 2027.1: fold `channel_in`/`channel_out` into one payload property in
`build_package.yml` to free up room.

### 2026-12-16: sherpa redispatched

The first sherpa run failed on linux in package_build.yml's "Install ska_helpers" step, before
sherpa was built: ska_helpers was not in claudius yet. The driver had sent
`install_ska_helpers: true` (left out as the default). Now `--extra` packages get
`install_ska_helpers: false`. Cancelled run 49726272907 and redispatched.

Follow-up for master: in that step `if [ !$err ]` is always true, so it tries to install even when
`conda search` found nothing. It should be `if [ $err -eq 0 ]`.

### 2026-12-16: bootstrap packages and sherpa in claudius

Runs 49726220659, 49726223218 and 49726651167 succeeded. claudius now has ska_helpers 0.20.1
(noarch), testr 4.14.0 (linux-64, osx-arm64, osx-64, win-64) and sherpa 4.19.0 py314 (linux-64,
osx-arm64, osx-64; Windows skipped by the recipe). sherpa's linux dependencies: fftw, libgcc,
libstdcxx, numpy >=2.5.5,<3, pytest, python 3.14, setuptools, six.

### 2026-12-16: dispatch the remaining 65 packages

```
python build_all_packages.py --channel claudius --skare3-branch 2027.0-branch --skip-bootstrap
```

All 65 dispatches accepted around 05:35 UTC. They queue on the sot/skare3 runners (4 jobs per
package).

### 2026-12-16: results of the 65 builds

59 succeeded, 6 failed. When one platform fails, the upload job is skipped, so a failed package
is missing from claudius on every platform.

| package | run | platform | cause |
|---|---|---|---|
| backstop_history | 49727810129 | linux (first to fail) | tag is `v3.2.1`, the driver sent `3.2.1` |
| Quaternion | 49727828592 | linux | recipe dir is `pkg_defs/Quaternion`, the driver sent `quaternion` (noarch, so only the linux job builds) |
| obc_rate_noise_plots | 49727824895 | macOS Intel | network timeout reaching cxc and anaconda.org (transient) |
| chandra_time | 49727813032 | Windows | `The input line is too long.` when conda-build activates the compiler |
| ska_numpy | 49727836302 | Windows | same |
| xija | 49727847635 | Windows | same |

Driver fixes (commit "build_all_packages.py: recipe names from git, tags with v prefix"): the
recipe directory name comes from `git ls-tree`, because the macOS checkout can differ in case
from git, and the tag is the repository's release tag whose version matches, `v` prefix included.

The Windows failure hits exactly the three recipes that use `{{ compiler(...) }}`; other
arch-specific packages build fine on Windows. Last good compiled Windows build: xija 4.37.0
win-64, 2026-04-06. Since then package_build.yml changed in 9227038, cfe4877 and c0f6722
(May–July 2026), and the runner image and conda-forge's `vs2022_win-64` activation have changed
too. The pwsh build step also logs `EnvironmentNameNotFound: conda-build` before building.
Suspect: the `egor-tensin/vs-shell` step already puts the VS environment on PATH, and
`vs2022_win-64` adds it again, so PATH goes past cmd.exe's 8191-character limit. To be tested
in sot/test-actions.

### 2026-12-16: rebuilt backstop_history, Quaternion, obc_rate_noise_plots

```
python build_all_packages.py --channel claudius --skare3-branch 2027.0-branch \
    --package backstop_history --package quaternion --package obc_rate_noise_plots
```

Runs 49801947020, 49801947039 and 49801948729 succeeded. 64 of 67 packages are in claudius; still
missing: chandra_time, ska_numpy and xija (Windows compiler failure).

### 2026-12-16: Windows compiler failure confirmed in sot/test-actions

Added `.github/workflows/test_windows_compiler.yml` to sot/test-actions (workflow_dispatch; the
Windows steps of package_build.yml, building xija 4.37.0 from claudius with and without the
`egor-tensin/vs-shell` step; no upload). Run 49803945070:

| vs-shell | PATH length before build | result |
|---|---|---|
| yes | 5320 characters, 112 entries | `The input line is too long.` |
| no | 3117 characters, 83 entries | built `xija-4.37.0-py314_0.conda`; `core_1.cp314-win_amd64.pyd` compiled with MSVC 14.44 via `vs2022_win-64` |

conda-build's `vs2022_win-64` activation runs vcvars64 itself, so the vs-shell step is redundant
and its extra PATH pushes the second activation past cmd.exe's 8191-character limit. Same failure
mode as conda-forge/ocaml-feedstock#200. Runner image: windows-2022 20261207.389.

Fix (master): remove the "Set up Visual Studio shell (Windows)" step from package_build.yml.

### 2026-12-16: same failure on master with last year's settings

Dispatched `build-package` for xija 4.37.0 with master's defaults (python 3.13, numpy 2.3,
channel test, upload false). Run 49806041886: linux and both macOS jobs succeed, Windows fails
with `The input line is too long.` So the failure is not specific to py3.14 or claudius: master's
Windows builds of compiled packages are broken today.

Fix committed on local master (c8e85d4 "package_build workflow: remove vs-shell step"), not
pushed yet.

### 2026-12-16: compiled packages rebuilt, all packages in claudius

After c8e85d4 ("package_build workflow: remove vs-shell step") was pushed to master:

```
python build_all_packages.py --channel claudius --skare3-branch 2027.0-branch \
    --package chandra_time --package ska_numpy --package xija
```

Runs 49818142559, 49818139870 and 49818139090 succeeded, Windows included. The dry run now
reports all 67 packages in claudius. Phase 2 done.

## Phase 3: solve the core set

### 2026-12-16: ska_parsecm, mazy, matplotlib selector

- The first local solve failed: ska_parsecm (in ska3-flight-latest, not in ska3-flight) was not in
  claudius. `build_all_packages.py` now reads ska3-flight-latest too (default `--meta`), and
  ska_parsecm 4.0.1 was built (run 49831114163).
- Added mazy to ska3-flight-latest (it was already in ska3-flight).
- ska3-core-latest: `matplotlib [osx]` was missing the `#` of its selector.

### 2026-12-16: local solve with solve_latest.py

`pkg_defs/ska3-core-latest/solve_latest.py` solves ska3-core-latest + ska3-flight-latest +
`base_environment.yml` + `pins.yaml` for linux-64, osx-arm64 and win-64 from one machine, with
`conda create --dry-run --json` (libmamba solver; claudius first, then conda-forge, strict
channel priority). Run from the Mac with the base conda (25.7.0):

```
~/miniforge3/bin/python pkg_defs/ska3-core-latest/solve_latest.py --out-dir solve
```

It writes `ska3-flight-{ubuntu,macos,windows}.json` (the input of `combine_arch_meta.py`) and
`report.md`. The base solve takes under a minute; the blocker analysis (re-solve each held-back
package at its latest version) took 80 minutes. `--no-blockers` skips it.

`pins.yaml` sets only virtual packages: `__glibc 2.39` and `__osx 14.0`. These are arbitrary and
gave the same solve as no constraint (see the comments there). No package pins.

Result: linux-64 610, osx-arm64 572, win-64 528 packages. Same core versions on all platforms
(numpy 2.5.5, scipy 1.18.1, matplotlib-base 3.11.2, astropy 8.0.3, pandas 3.1.2, numba 0.68.1,
pyqt 5.15.11, qt-main 5.15.15). quaternion and sherpa come from claudius; no PyPI packages.

Packages held below their latest conda-forge version:

- Linux only, about 25 (icu, zstd, sqlite, libllvm23/libclang, harfbuzz/pango, libpq, gstreamer,
  libcups, libcurl, nodejs, sip, ...): conda-forge's `qt-webengine 5.15.15` was last built for
  linux-64 in January 2026 and pins `libcups <2.4` and `libevent <2.1.13`, which forces an older
  `qt-main` build and its library stack. pyqtwebengine is used by aperoll
  (`widgets/proseco_view.py`, `widgets/starcat_review.py`). Accepted: Qt5 will not get new
  builds; the fix is the move to Qt6.
- All platforms: conda-forge migrations still in progress (libmamba 2.10 not rebuilt for simdjson
  5.4; openssl 4; tk 9; python-dateutil 4; libarrow for the aws-* and libprotobuf updates;
  docutils capped by sphinx). Accepted.

The report's "Ska packages in conflict" column is not reliable: compiled Ska packages (sherpa,
xija) appear in every conflict that involves python. The Qt cause was found by reading the
`qt-main` and `qt-webengine` dependencies directly.

### 2026-12-16: ska3-core-latest cleanup

Removed `hepmc2`, `lhapdf` and `libclang-cpp21.1` (linux) from ska3-core-latest: they came from
conda-forge's `sherpa`, an unrelated particle-physics package. Re-solve: on linux these three and
libllvm21 go away, nothing else changes on any platform.

### 2026-12-16: ska3-core and ska3-flight meta.yaml generated locally

Same commands as the combine-arch job of `conda_meta.yml`, on the local solve's JSON files:

```
python combine_arch_meta.py --name ska3-core --version 2027.0 \
    --out pkg_defs/ska3-core/meta.yaml \
    --env linux=solve/ska3-flight-ubuntu.json \
    --env osx=solve/ska3-flight-macos.json \
    --env win=solve/ska3-flight-windows.json \
    --not-in pkg_defs/ska3-flight-latest/meta.yaml --exclude ska3-flight
python combine_arch_meta.py --name ska3-flight --version 2027.0 \
    --out pkg_defs/ska3-flight/meta.yaml \
    --env linux=solve/ska3-flight-ubuntu.json \
    --env osx=solve/ska3-flight-macos.json \
    --env win=solve/ska3-flight-windows.json \
    --in pkg_defs/ska3-flight-latest/meta.yaml --include ska3-core --build "noarch: generic"
```

`--include ska3-core` does nothing, because ska3-core is not in the environment, so
`ska3-core ==2027.0` was added to ska3-flight by hand (last year too: 4747f19).
ska3-core goes from 573 to 595 packages. ska3-flight gains ska_parsecm, which was in
ska3-flight-latest but missing from ska3-flight.

The meta.yaml files carry the final version (2027.0), never an rc version: for an rc, the build
replaces it (`ska_builder.py --ska3-overwrite-version`, which rewrites both `version:` and
`ska3-* ==` dependencies), so the final release needs no edit.

### 2026-12-16: 2027.0rc1

- GitHub release `2027.0rc1` (prerelease, target `2027.0-branch`, title "ska3-flight 2027.0rc1").
  Run 49862822580 failed at sanity_check: `skare3-release-check` requires a pull request titled
  `2027.0` from `sot:2027.0-branch` (open, for a prerelease). Opened draft PR #1752 "2027.0" (last
  year: #1616, closed unmerged) and re-ran: success. The release builds every `pkg_defs/ska3-*`
  package whose version is 2027.0 (ska3-core, ska3-flight, ska3-core-latest, ska3-flight-latest);
  ska3-perl (2026.14) is not built. The regression job is disabled on this branch.

### 2026-12-16: conda_meta.yml fixes (master)

- 24f7bbb "conda_meta workflow: skip_perl payload flag": with `"skip_perl": true` in the payload,
  the ska3-perl install, combine and build steps are skipped.
- b5bc229 "conda_meta workflow: python 3.12 in combine step": `actions/setup-python` no longer
  finds Python 3.9 on ubuntu-latest (run 49863110663 failed there after all three installs
  succeeded).

Dispatch:

```
gh api -X POST repos/sot/skare3/dispatches --input - <<EOF
{"event_type": "conda-meta-yaml", "client_payload": {"version": "2027.0rc1",
 "skare3_branch": "2027.0rc1", "channel": "claudius", "python_version": "3.14", "skip_perl": true}}
EOF
```

### 2026-12-16: perl packages

- The existing ska3-perl 2026.14 cannot be reused: it pins exact versions of last year's shared
  libraries (e.g. `expat 2.7.3`).
- ska3-perl-latest from the flight channel solves with the new set on osx-arm64 as is. On linux-64
  it fails because of two recipes in sot/skare3-static:
  - `perl-extended-deps` lists `blas` and `mkl_fft` (unused; its .so files link only OpenSSL).
    conda-forge's newest `blas-devel` (MKL) requires `mkl-devel 2026.1`, the core has
    `mkl 2026.2.1`.
  - `perl-astro-fits-cfitsio` requires `zlib ==1.3.1`.
  Everything else that fails (perl-pdl, perl-chandra-time, perl-ska-*, ...) fails only through
  these two. Plan: rebuild these two on linux with the recipe fixes, keeping `gsl 2.7` and
  `cfitsio 4.5.0` in host so the existing perl-pdl and perl-astro-fits-cfitsio-simple builds still
  work.

### 2026-12-16: conda_meta.yml verification against the local solve

- Run 49871858200 (staged install with `install_from_scratch.py`): on linux and osx it installed
  conda-forge's `sherpa` 3.0.0 (particle physics) instead of ours, bringing compilers, cmake,
  lhapdf, hepmc3 and `pyhepmc3` from PyPI. conda_meta.yml adds conda-forge after the Ska
  channel, so conda-forge has priority, and `install_from_scratch.py` installs only quaternion
  explicitly from the Ska channel. The staged install also gave python 3.14.7 and hdf5 1.14.6.
- New `pkg_defs/ska3-core-latest/install_from_meta.py` (selectors shared with solve_latest.py in
  `recipe_selectors.py`) installs exactly the pins of `pkg_defs/ska3-core` and
  `pkg_defs/ska3-flight`: Ska channel first, conda-forge second, strict priority.
- Master: 951fbe7 "conda_meta workflow: from_meta payload flag" runs it instead of the staged
  install; 9c0a988 "conda_meta workflow: conda-build in base env" (as package_build.yml, else
  `conda build` is not found on Windows).
- Run 49890561622 (`"from_meta": true, "skip_perl": true`, skare3_branch 2027.0-branch):
  linux 610, osx 572, win 528 packages, identical to the local solve; no PyPI packages. The
  regenerated ska3-core is identical to the committed one; ska3-flight differs only by the
  missing `ska3-core` line (`--include ska3-core` does nothing). The Windows metapackage build
  failed before 9c0a988.
- HDF5 2.2.0 (new) and 1.14.6 (2026 flight): files written, appended and read across versions
  with pytables and h5py, no problems found. Still to check with real kadi and cheta files.

### 2026-12-16: perl packages in claudius-perl

- Javier, kady: rebuilt `perl-extended-deps` (build 4) and `perl-astro-fits-cfitsio` (build 1) from
  sot/skare3-static; the other perl packages were copied from hope-perl into claudius-perl.
  `ska3-perl-latest` itself is not in claudius-perl yet.
- Local dry-run solve (2027.0 core and flight pins + ska3-perl-latest requirements; claudius,
  claudius-perl, conda-forge, strict priority) fails on linux-64 and osx-arm64: the copied
  `perl-io-tty 1.20` build 1 requires `zlib ==1.3.1`, while the core has zlib 1.3.2 (sqlite and
  others require libzlib >=1.3.2).
- With that pin removed in a local copy of the claudius-perl repodata, both subdirs solve (linux
  644, osx 582 packages) and no core or flight pin changes. The perl-only additions (cos7 sysroot,
  watch_cron_logs 4.2.1 linux / 4.2.2 osx) are the same as in ska3-perl 2026.14.
- To do: rebuild `perl-io-tty` with `zlib` unpinned (host and run), build 2, on linux-64 and
  osx-arm64; copy `ska3-perl-latest 2025.1` from hope-perl. The conda_meta workflow adds only the
  payload channel and conda-forge; last year the perl packages and ska3-perl-latest were also in
  the hope channel.

### 2026-12-17: full testr (HEAD and OSX), fixes on branches

- Javier: full `run_testr` with ska3-flight 2027.0rc1 + ska3-perl packages from claudius, on kady
  (Rocky, glibc 2.39) and macOS. HEAD: 72 pass, 23 fail. OSX: 64 pass, 10 skipped, 21 fail.
- Fixed on local branches (not pushed), not yet in the tested packages:
  - hopper `numpy-resize`: `ndarray.resize` refcheck false positive on Python 3.14 (hopper unit
    tests, starcheck regression).
  - starcheck and razl `remove-plot-date`: `Axes.plot_date` removed in matplotlib 3.11.
  - chandra_aca, cxotime, xija `numpy-shape-assignment`: `.shape =` deprecated in NumPy 2.5.
    Source of nearly all `post_check_logs` failures (acis_thermal_check, chandra_limits, cheta,
    cxotime, maude, mica, proseco, sparkles, xija) and of razl `test_bad_fid_star_position`.
  - With the hopper, starcheck and cxotime fixes installed in a clone of the rc1 env, the
    starcheck regression passes on macOS.
- External / accepted: MAUDE lacks ASVT test data (3 chandra_aca, 1 maude); kadi sklearn
  InconsistentVersionWarning for dpa_power_model.joblib (left as is).
- New:
  - mica `test_cda` (5 tests, both OS): the Ocat web service added columns `irtf`, `xrism`,
    `ixpe`; the expected column list in the test needs them.
  - agasc: pytest `PytestRemovedIn10Warning`, `zip` passed to `parametrize` in
    `test_agasc_healpix.py::test_get_functions_dec_order_vs_healpix`.
  - HEAD only: `arc5gl --stdin` exits at start-up with an error from a perl `Env.pm` (line 258)
    raised in `CXC::Archive` (arc5gl line 779); fails cheta `test_make_archive_long.sh` and mica
    `test_update_l1_archive`. Full message not in the logs.
  - find_attitude `test_unit_head`: not installed; it is in ska3-aca, not ska3-flight
    (find_attitude 3.6.1 is in claudius).

### 2026-12-17: arc5gl failure on kady (HEAD)

- In ska3-flight-2027.0rc1 on kady, `arc5gl` (and `App::Env::import("ASCDS")`) fails:
  `bin/sysarch: line 1010: !var: unknown variable`, from `App/Env/ASCDS.pm` line 34. The same
  commands work in ska3-flight. `IO::Pty` works in both, so perl-io-tty is not the cause.
- Cause: claudius has `perl-cxc-sysarch 1.00` (copied from hope-perl); flight has `1.1` build 1
  (2026-09-29), built from sot/skare3-static 83cecad "Add Rocky to sysarch" / f3d3920. hope-perl was
  filled at the 2026.0 update and does not have later perl rebuilds.
- flight's `perl-io-tty 1.20` build 3 is conda-forge's package (conda-forge/perl-io-tty-feedstock
  d2c08fd), not a skare3-static build; ska3-perl pins only the version. Its files are identical to
  the skare3-static build 1 apart from `vendor_perl` vs `site_perl`.
- Comparing the newest perl packages in flight and claudius, only perl-cxc-sysarch (and
  perl-io-tty build 3) are newer in flight. Next time: copy perl packages from flight, not from
  the previous update's perl channel.

### 2026-12-17: package PRs and tracking issue

- Tracking issue: sot/skare3#1753 (PRs, branch names, failures not fixed by code).
- PRs: sot/hopper#26 (`numpy-resize`), sot/starcheck#468 and sot/razl#18 (`remove-plot-date`),
  sot/chandra_aca#214, sot/cxotime#56, sot/xija#154 (`numpy-shape-assignment`),
  sot/agasc#211 (`parametrize-list`), sot/mica#328 (`ocat-new-columns`).
- Next: build these branches into the test environments, rerun testr on kady and macOS.

### 2026-12-17: ska3-perl for 2027.0rc2

- Javier copied `perl-cxc-sysarch 1.1` (linux-64) and `perl-io-tty 1.20` build 3 (linux-64,
  osx-arm64) from flight into claudius. `ska3-perl-latest 2025.1` is in claudius.
- The ska3-perl step of `conda_meta.yml` ran `mamba install ska3-perl-latest` with conda-forge
  first and flexible priority. A local dry run (`ska3-flight==2027.0rc1 ska3-perl-latest`) with
  that setup takes conda-forge's `perl-io-tty 1.31` and `perl` build 10 on linux-64 and
  osx-arm64, and conda-forge builds of gsl, cfitsio, sysroot, xorg-libxft and others on linux-64.
  With claudius first and strict priority: linux 647, osx 585 packages, sysarch 1.1, io-tty 1.20
  build 3, no ska3-flight pin changes.
- Master: a7f4d36 "conda_meta workflow: ska3-perl from Ska channel, strict priority". The perl
  packages are a closed set from the Ska channel; conda-forge only provides libraries already
  pinned by ska3-core.
- Dispatch (run 50143932088):

```
gh api -X POST repos/sot/skare3/dispatches --input - <<EOF
{"event_type": "conda-meta-yaml", "client_payload": {"version": "2027.0",
 "skare3_branch": "2027.0-branch", "channel": "claudius", "python_version": "3.14", "from_meta": true}}
EOF
```

  All jobs succeeded, including the Windows metapackage build (fixed by 9c0a988). ska3-core and
  ska3-flight are identical to the committed files (apart from the `ska3-core ==2027.0` line).
  The generated `pkg_defs/ska3-perl/meta.yaml` (2027.0) is committed as is: sysarch 1.1, io-tty
  1.20, xorg-libxft 2.3.8, same as the local strict solve; blas/mkl packages are gone.
