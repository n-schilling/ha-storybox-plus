# Storybox Plus: development

Back to the [README](../README.md).

```bash
uv venv --python 3.14 && uv pip install -r requirements_test.txt \
  -c "https://raw.githubusercontent.com/home-assistant/core/$(sed -n 's/^pytest-homeassistant==//p' requirements_test.txt)/homeassistant/package_constraints.txt"
scripts/check.sh
```

`scripts/check.sh` runs what CI runs: ruff, the changelog and translation checks, mypy, the tests with their coverage threshold, the page checks and hassfest in Docker (`--no-page`, `--no-hassfest` leave them out). The page check is not part of CI: run `scripts/check.sh` before a release that changes the page.

The cloud access lives in `custom_components/storybox_plus/cloud/` and imports nothing from Home Assistant, so it can be tested on its own; its README collects what is known about the API. Endpoints and payloads were learned from the official app and from the community project [HA-Toniebox](https://github.com/git4sim/HA-Toniebox) (MIT); the code here is written from scratch.

The page checks start a throwaway Home Assistant, reachable from this machine only, whose integration talks to a made-up cloud (`scripts/panel/demo_cloud.py`: one household, a Toniebox 2 that plays, confirms its alarm and rings on demand, a Toniebox 1, invented figures, bedtimes, listening times and charges). They drive the page in a headless browser (Home Assistant's frame with the four areas and each page's tab on every page, the header's stamp, refresh and integration button, old addresses and a change of the query alone, boxes and figures as subpages with a back arrow, settings rows with their (i) and the one save button for box settings, night mode, figure settings, the household and the preferences, bedtimes added, switched and deleted, the wake-up light in its tab with its shortcuts, the next alarm in the player and its ringing, the charge history by keyboard, search and the kind filter, favourites, rearranging, uploading and removing all chapters, keep awake set in a box's settings and switched on in the player (it stays on for the pictures), lists made, filled and exported, whole Tonies as favourites, a Tune among the figures with its chapters, laid on and taken off, in a list and with its listening, refreshing from Tonies, a file kept in the library, renamed, added to a figure and deleted, uploading from other devices (off, the users' card, the page of the home network), content from a code in a creative figure's Add view (a wrong code refused with one error line), the listening summary and times with their words for screen readers, the setup steps, numbers and a comma typed back in German, counting switched off and on, recording the live channel, the start at the setup without a loaded account, the dashboard card, phone width in dark mode, no page for non-administrators) and stop Home Assistant again. They need their own environment:

```bash
uv venv --python 3.14 .venv-panel && uv pip install --python .venv-panel/bin/python -r requirements_panel.txt \
  -c "https://raw.githubusercontent.com/home-assistant/core/$(sed -n 's/^homeassistant==//p' requirements_panel.txt)/homeassistant/package_constraints.txt"
```

They use an installed Google Chrome, otherwise Playwright's Chromium (`.venv-panel/bin/python -m playwright install chromium`). The pictures in the README and under `docs/` come from the same run, which takes all of them anew; keep those whose content changed:

```bash
.venv-panel/bin/python -I scripts/panel/check_panel.py --screenshots docs/screenshots
```

Releases: CI runs on `dev`; once it is green, push that commit to `main`. CI does not run again there: the release workflow checks that CI passed for the commit, then tags the version from `manifest.json` and publishes a GitHub release with its CHANGELOG section; the Marketplace offers it as an update.

For testing on a Home Assistant OS host before a release (copies the files, writes the deployed commit for the page and restarts Home Assistant):

```bash
scripts/deploy.sh <ssh-host>
```

The page shows the version and that commit at the bottom; `-dirty` marks files that differ from it.

To see which genres, minimum ages and languages the bought figures of an account carry, `scripts/library_values.py` signs in once (e-mail and password asked for in the terminal, not stored; no offline token, so Home Assistant's login stays as it is), reads the library and prints each value with how many figures carry it. `--out file.json` also writes every figure with its values; that file holds titles and IDs of the account, keep it private. Standard library only:

```bash
python3 scripts/library_values.py
```
