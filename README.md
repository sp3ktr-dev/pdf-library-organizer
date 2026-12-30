# PDF & EPUB Library Organizer

A command-line tool that takes a messy folder of tech PDFs and EPUBs (the kind
you accumulate from years of Humble Bundle purchases) and turns it into a
categorized, cleanly-named library with an auto-generated index.

Built to organize my own ~200-file ebook collection, sitting on a home NAS,
after realizing I owned three copies of the same book under three different
filenames and had no idea what half of them actually were.

## What it does

- **Extracts a real title** for each book from its metadata — PDF document
  info or an EPUB's `dc:title` — falling back to a cleaned-up filename when
  metadata is missing, generic ("Untitled"), or corrupted (some exports leave
  truncated titles with a stray `...` or `.md` baked in — this tool detects
  and discards those rather than trusting them).
- **Handles PDF and EPUB** side by side. EPUB support uses only the Python
  standard library (an EPUB is a zip file whose `container.xml` points at an
  OPF package file holding the title), so there's nothing extra to install.
- **Sorts into category folders** by keyword matching against the title and
  filename — Linux, Networking, Security, Cloud (split by provider), DevOps,
  AI/ML, Python, Software Architecture, Certifications, and more. Fully
  configurable via a keyword list at the top of the script.
- **Renames consistently** to `Title-With-Dashes.pdf` or `.epub`. The real
  extension is kept, so a PDF and an EPUB of the same book land in the same
  folder without overwriting each other.
- **Detects true duplicates** by hashing file content (not just filename) —
  a byte-identical copy under a different name gets deleted instead of kept
  as a redundant `-2` file.
- **Cleans up macOS junk** — `._*` AppleDouble sidecar files and `.DS_Store`,
  which otherwise get misread as corrupt books and pollute the results.
- **Idempotent** — safe to re-run against a library that's already partly (or
  fully) organized. Already-correctly-placed files are left alone rather than
  being re-processed into a duplicate copy of themselves.
- **Writes a library index** (`library-index.md`) — a full, categorized
  Markdown listing of the organized library, with each entry tagged `[PDF]`
  or `[EPUB]`, regenerated fresh on every run.
- **Dry-run by default workflow** — always preview the full plan before
  anything moves or deletes.

## Usage

```bash
pip install pypdf

# Preview what would happen — nothing is moved or deleted
python3 organize_pdfs.py --source /path/to/books --dry-run

# Apply it
python3 organize_pdfs.py --source /path/to/books --execute
```

Re-running `--execute` later against the same folder (e.g. after dropping in
a batch of new books) only touches what's new — already-organized files and
the library index are handled correctly without duplicating anything.

On a network share, expect the scan to take a minute or two for a few hundred
files: the tool prints nothing until it has read every file's metadata.

## Customizing categories

Edit the `CATEGORIES` list near the top of `organize_pdfs.py`. Each entry is
`(category_name, [keywords])`; the first category whose keyword list matches
wins, so order matters — put more specific categories before general
catch-alls. Keywords match against a lowercased combination of the extracted
title and the original filename, so both spaced ("machine learning") and
unspaced ("machinelearning") variants are worth including for titles that
come from all-lowercase, no-space filenames.

## Notable problems solved along the way

- **macOS AppleDouble files masquerading as books** — files copied from a Mac
  leave behind hidden `._filename.pdf` sidecars with a binary header
  (`\x00\x05\x16\x07`) that `pypdf` can't parse. Early versions treated these
  as corrupt real files and used their name as a fallback title, which
  silently doubled the "duplicate" count. Fixed by filtering them out before
  processing, and cleaning them up on execute.
- **False-positive duplicates from re-scanning an already-organized
  library** — without an idempotency check, re-running the tool against a
  folder that included its own previous output treated every correctly-placed
  file as a "new" file colliding with itself, and renamed it into a `-2`
  copy. Fixed by comparing a file's current path against its computed target
  path and skipping when they already match.
- **Stale index on no-op runs** — an early-exit condition meant to handle
  "no books found at all" also fired when the library was fully up to date
  (zero *new* files to move), which skipped index regeneration entirely and
  left a stale index behind after using the tool over several sessions.
  Fixed by distinguishing "nothing exists" from "nothing new to do."
- **EPUBs that sat untouched** — the first version only globbed `*.pdf`, so
  EPUBs dropped into the library were silently ignored. Fixed by scanning for
  both formats case-insensitively (`.EPUB`, `.Pdf`, and so on) and carrying
  each file's real extension through the rename.

## Requirements

- Python 3.9+
- [`pypdf`](https://pypi.org/project/pypdf/) (PDF metadata)

## License

MIT
