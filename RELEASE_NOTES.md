v0.3.1: browse finds a dataset by word and shows its first rows

What was broken
- `open-ksa browse` listed organizations twice, first as a table of raw IDs.
- Only the first 20 datasets of an organization could be picked, and there was no way to search them.
- Typing 0 picked the last item in the list.

What works now
- Type a word to search organizations, or to narrow datasets by title.
- A number that is not on the list asks again.
- After a download, the first rows of a saved CSV or Excel file are shown.
- If the platform refuses or does not answer while browsing, one line says so and what to do.

What behaves differently
- `openpyxl` is installed with the package, to read Excel files.
- Interactive dataset lists are sorted by title.
- `browse_datasets` and `select_and_sample` return None when you quit at a prompt, and a wrong entry no longer raises `ValueError`.
- `open-ksa browse` no longer prints "No dataset selected." when you quit or nothing is found. It still exits with code 1.

v0.3.0: downloads save real files again

What was broken
- The platform changed its download links, so 0.2.0 saved no files and showed no error.
- The `open-ksa` command could say "Downloaded 1" when the download had failed.

What works now
- Files download again, under names taken from the dataset.
- Failed files are listed by name with the reason.
- A Python call that saves nothing prints why, even without `verbose=True`.

What behaves differently
- `open-ksa` exits with code 1 if anything failed or nothing was saved.
- A request that is refused, times out or gets a server error is tried up to 3 times, with short pauses. Each try waits up to 7 seconds.
- `get_dataset_resources` handles 4 datasets at once unless you set `max_workers`.
- `get_dataset_resources` reports a dataset that fails and carries on with the others.

v0.2.0 — CLI & Notebook enhancements

Overview
- Adds a usable CLI surface to run common workflows locally and in CI.
- Expands notebook integration to make quickstarts and data downloads smoother.
- Updates examples and tests to demonstrate the new CLI + notebook flows.

Highlights
- CLI: `open_ksa/cli.py` — new entrypoints and runtime flags for downloads and manifest operations.
- Notebook: `open_ksa/notebook.py` — improved orchestration for interactive notebooks; examples updated in `examples/workbooks/`.
- Examples: new/updated scripts in `examples/scripts/` showing CLI usage.
- Tests: added/updated contract and integration tests covering CLI and notebook behaviors.

Migration notes
- If you previously used the library programmatically, minimal API adjustments may be required — consult `README.md` examples.
- For automated CI runs, ensure the CLI entrypoint is available in your packaging (set console_scripts / install extras if needed).

Acknowledgements & contributors
- Thanks to contributors who added tests, examples, and documentation to support this release.