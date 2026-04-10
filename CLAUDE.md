# CLAUDE.md — youtube_music_dler

Guide for AI assistants and new contributors. Keep this file up to date when the codebase changes significantly.

---

## Project Overview

**music-downloader** (v1.1) is a Python CLI utility that:
- Downloads the most recent videos from a configurable list of YouTube channels using **yt-dlp**
- Optionally extracts audio only (MP3, 192 kbps via FFmpeg)
- Splits video chapters into individual tracks when chapter markers exist
- Crops black/transparent borders from album cover thumbnails (OpenCV)
- Writes ID3v2 tags to MP3 files (mutagen) — artist, album, track number, year, cover art
- Tracks the last download date per channel to avoid re-downloading

**Python requirement:** 3.9+ (formatter targets 3.11)

**Author:** aubustou

---

## Repository Structure

```
youtube_music_dler/
├── music_downloader/          # Main package
│   ├── __init__.py            # Empty; package marker
│   ├── music_dler.py          # Core downloader + CLI entry point
│   ├── tagger.py              # ID3 tag writer (mutagen)
│   ├── crop_covers.py         # Thumbnail edge-cropper (OpenCV)
│   ├── spliter.py             # INACTIVE: manual FFmpeg split helper
│   └── cleanup.py             # INACTIVE: Windows folder cleanup
├── pyproject.toml             # Build system, deps, Black/isort config
├── .pre-commit-config.yaml    # Pre-commit hooks
├── .gitignore
└── README.md
```

Runtime config (not in the repo):
```
~/.yt-downloader/
└── last_dled_channels.json    # Channel list + state
```

Output (not in the repo):
```
~/Musique/
└── <channel_name>/
    └── <YYYYMMDD> - <title>/
        ├── Full - <title>.mp3       # Single-track video
        ├── 1 - <track_title>.mp3   # Chapter-split tracks
        ├── 2 - <track_title>.mp3
        ├── _ - thumbnail.jpg        # Cropped cover art
        └── <title>.info.json        # yt-dlp metadata
```

---

## Installation

```bash
python3.9 -m venv venv
venv/bin/python -m pip install .

# With dev extras:
venv/bin/python -m pip install ".[dev]"
```

---

## CLI Commands

| Command | Entry point | Purpose |
|---|---|---|
| `music-dler` | `music_downloader.music_dler:main` | Download all channels in config |
| `crop-covers` | `music_downloader.crop_covers:main` | Batch-crop thumbnails under `~/Musique` |

---

## Runtime Configuration

The file `~/.yt-downloader/last_dled_channels.json` is a JSON array of channel objects:

```json
[
  {
    "name": "My Channel",
    "url": "https://www.youtube.com/channel/UC.../videos",
    "only_music": true,
    "last_date": "2024-01-15T10:30:00",
    "album_regexes": [],
    "track_regexes": []
  }
]
```

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string | yes | Human label; becomes the folder name under `~/Musique/` |
| `url` | string | yes | Any URL yt-dlp understands (channel, playlist, video) |
| `only_music` | bool | yes | `true` → extract MP3 audio; `false` → keep video |
| `last_date` | string | no | ISO 8601 timestamp; auto-written after each run |
| `album_regexes` | list[str] | no | Custom regex patterns for album/date parsing (see below) |
| `track_regexes` | list[str] | no | Custom regex patterns for track number/title parsing |

`last_date` is updated immediately after each channel finishes, so a crash mid-run still saves progress for completed channels.

---

## Architecture & Data Flow

```
main()
  └── for each channel in last_dled_channels.json:
        download_music(name, url, only_music, last_date, album_regexes, track_regexes)
          ├── Build yt-dlp options (outtmpl, postprocessors, date filter)
          ├── Set global CURRENT_PUBLISHER_*_PATTERNS from channel regexes
          └── YoutubeDL.download([url])
                ├── dl_hook() — updates ProgressBar while downloading
                ├── pp_hook() — prints "Done processing..." after conversion
                └── FileCleanerPostProcessor.run()  [per-file, after conversion]
                      ├── crop_edges(thumbnail, overwrite=True)
                      └── tag_folder(parent_folder, album_patterns, track_patterns, thumbnail)
                            └── to_tags(mp3_file, ...)  [per MP3]
```

The yt-dlp post-processor pipeline order (set in `ydl_opts["postprocessors"]`):
1. `FFmpegExtractAudio` → MP3 192 kbps (only when `only_music=True`)
2. `FFmpegSplitChapters` → splits into numbered tracks if chapters exist
3. `FFmpegThumbnailsConvertor` → converts thumbnail to JPG (runs `before_dl`)
4. `FileCleanerPostProcessor` → crops cover, writes ID3 tags (custom, added via `add_post_processor`)

---

## Key Modules

### `music_downloader/music_dler.py`

**Constants:**
```python
MUSIC_PATH = Path().home() / "Musique"   # Download root
CONFIG_PATH = Path.home() / ".yt-downloader"
LAST_DLED_CHANNELS = CONFIG_PATH / "last_dled_channels.json"
```

**Global state (be careful):**
```python
current_bar: Optional[ProgressBar]       # Active progress bar instance
CURRENT_PUBLISHER_ALBUM_PATTERNS: list[Pattern]  # Set per-channel before download
CURRENT_PUBLISHER_TRACK_PATTERNS: list[Pattern]
```

**Key types:**
- `DownloadStep` (TypedDict) — payload delivered to `dl_hook`
- `Channel` (TypedDict) — one entry from `last_dled_channels.json`

**Key classes/functions:**
- `MyLogger` — suppresses noisy `[download]` lines from yt-dlp
- `dl_hook(dl_step)` — progress bar callback
- `pp_hook(d)` — post-processor status callback
- `FileCleanerPostProcessor` — yt-dlp `PostProcessor` subclass; calls `crop_edges` and `tag_folder`
- `download_music(...)` — configures and runs a single channel download
- `main()` — reads config, loops channels, writes updated `last_date`

### `music_downloader/tagger.py`

**Constants:**
- `HYPHENS` — set of em-dash/en-dash variants normalised to `-`
- `TO_CLEAN` — invisible Unicode characters stripped from filenames
- `PREFIXES` — articles ("the ", "le ", "la ", …) moved to end for sort key

**Key functions:**
- `tag_folder(folder, channel_album_regexes, channel_track_regexes, cover_path)` — globs `*.mp3`, parses album info from the folder name, calls `to_tags` per file. When only one MP3 exists it is treated as a single-track album. When multiple exist, any file starting with `Full` is deleted (it is the unsplit original).
- `to_tags(file_, album, album_artist, album_artist_sort, release_date, cover_path, publisher, channel_track_regexes)` — writes raw ID3v2 frames using mutagen: `TALB`, `TIT2`, `TPE1`, `TPE2`, `TPUB`, `TRCK`, `TYER`, `TSO2`, `APIC`.

**Note:** `USE_EASYID3` and `USE_REGEXES` booleans exist in the module but are unused in the current flow. `tagger.py:main()` is a standalone dev helper for a hardcoded path — it is not a CLI entry point.

### `music_downloader/crop_covers.py`

- `crop_edges(image_path, overwrite=False)` — reads image with OpenCV, finds bounding box of non-zero pixels, writes cropped image. When `overwrite=True` the original is replaced in place.
- `main()` — batch-crops all `*.jpg` under `~/Musique/**`.

### `music_downloader/spliter.py` (INACTIVE)

Manual reference script for constructing FFmpeg split commands. Not connected to the main pipeline. Contains hardcoded data. Do not call from production code.

### `music_downloader/cleanup.py` (INACTIVE)

Windows-specific script for removing empty download folders (hardcoded path `K:\Mp3\Boxon`). Not connected to the main pipeline.

---

## Regex Patterns

### Album patterns (matched against the folder basename)

Built-in patterns (tried in order after any channel-specific ones):
```
(?P<release_date>[0-9]{8}|NA) - (?P<album_artist>.*) - (?P<album>.*)
(?P<release_date>[0-9]{8}|NA) - (?P<album>.*)
```

Named groups: `release_date` (YYYYMMDD or "NA"), `album_artist`, `album`.

### Track patterns (matched against the MP3 stem)

Built-in patterns:
```
(?P<track_number>\d+) - (?P<artist>.*) - (?P<title>.*)
(?P<track_number>\d+) - (?P<title>.*)
(?P<track_number>Full) - (?P<artist>.*) - (?P<title>.*)
(?P<track_number>Full) - (?P<title>.*)
```

Named groups: `track_number`, `artist`, `title`. `Full` is normalised to `"1"`.

Channel-specific patterns from `album_regexes` / `track_regexes` are prepended and tried first.

---

## Development Setup

```bash
# Install with dev extras
venv/bin/python -m pip install ".[dev]"

# Install pre-commit hooks
venv/bin/pre-commit install

# Run hooks manually
venv/bin/pre-commit run --all-files
```

Pre-commit hooks enforced (`.pre-commit-config.yaml`):
- trailing whitespace, end-of-file newline, merge conflict detection
- `check-json`, `check-toml`, `check-yaml`, `check-docstring-first`
- `debug-statements` (no `pdb` left in)
- `isort` (v5.10.1)
- `beautysh` (shell scripts)
- `black` (v23.12.1)

---

## Code Formatting & Linting

| Tool | Config location | Notes |
|---|---|---|
| **black** | `[tool.black]` in `pyproject.toml` | line-length=88, target py311 |
| **isort** | `[tool.isort]` in `pyproject.toml` | profile=black |
| **autoflake** | `[tool.autoflake]` in `pyproject.toml` | removes all unused imports |
| **ruff** | dev dep, no config file yet | use for fast lint checks |
| **mypy** | dev dep, no config file yet | type-check as needed |
| **bandit** | dev dep | security linting |

Always run `black` and `isort` before committing. The pre-commit hooks enforce this.

---

## Testing

There are **no automated tests** in this repository. `pytest` is listed as a dev dependency but no test files exist.

Manual verification steps:
1. Set up a `last_dled_channels.json` with a known channel URL and a recent `last_date`.
2. Run `music-dler` and check that files appear under `~/Musique/<channel_name>/`.
3. Inspect MP3 tags with a tag viewer (e.g. `mutagen` in a Python shell, or `eyeD3`).
4. Confirm `last_date` is updated in `last_dled_channels.json`.

---

## Conventions for AI Assistants

- **Formatting:** Always format with `black` (88-char lines) and sort imports with `isort --profile black`.
- **Type hints:** Use `TypedDict` for structured dicts, `Optional[X]` for nullable values, `list[X]` (lowercase) for collections. `pathlib.Path` over raw strings for file paths.
- **No async:** The codebase is fully synchronous. Do not introduce `asyncio`, `threading`, or `concurrent.futures` unless explicitly requested.
- **No new abstractions for one-off code:** Prefer direct inline logic. Do not create helpers for single-use operations.
- **No unnecessary comments:** Only add comments where logic is non-obvious.
- **Global state:** `current_bar` and `CURRENT_PUBLISHER_*_PATTERNS` are module-level globals reset per channel run. Be aware of this when modifying `download_music` or `FileCleanerPostProcessor`.
- **Dependencies:** Add new dependencies to `[project.dependencies]` in `pyproject.toml`. Dev-only tools go under `[project.optional-dependencies] dev`.
- **Do not activate dead code:** `USE_EASYID3`, `USE_REGEXES`, `spliter.py`, and `cleanup.py` are intentionally inactive. Do not wire them in without explicit instruction.
- **Config file is live state:** `last_dled_channels.json` is written on every channel completion. Edits to it take effect on the next run.
