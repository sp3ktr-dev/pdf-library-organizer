#!/usr/bin/env python3
"""
PDF Library Organizer
======================
Scans a folder of PDFs, figures out a clean title for each one (from PDF
metadata, falling back to a cleaned-up filename), sorts them into
category subfolders by keyword matching, renames them consistently, and
writes out a library-index.md listing everything by section.

Usage:
    python3 organize_pdfs.py --source /path/to/pdfs --dry-run
    python3 organize_pdfs.py --source /path/to/pdfs --execute

Always run --dry-run first and review the printed plan before --execute.
Requires: pip install pypdf
"""

import argparse
import hashlib
import re
import shutil
import sys
from collections import defaultdict
from pathlib import Path

try:
    from pypdf import PdfReader
except ImportError:
    print("Missing dependency. Install it with: pip install pypdf --break-system-packages")
    sys.exit(1)

# ----------------------------------------------------------------------
# Category keywords — first match wins, so order matters (most specific
# categories first, catch-alls last). Add/adjust freely.
# ----------------------------------------------------------------------
CATEGORIES = [
    ("Networking", [
        "networking", "network+", "ccna", "ccnp", "cisco", "routing",
        "switching", "tcp/ip", "subnet", "vlan", "wireshark", "network security",
        "sdn", "bgp", "ospf", "mpls", "vpn", "firewall",
    ]),
    ("Cloud-AWS", [
        "aws", "amazon web services", "solutions architect", "ec2", "s3 ",
        "lambda", "cloudformation",
    ]),
    ("Cloud-Azure", [
        "azure", "microsoft cloud",
    ]),
    ("Cloud-GCP", [
        "google cloud", "gcp ",
    ]),
    ("Cloud-General", [
        "cloud computing", "cloud architecture", "cloud native", "terraform",
        "multicloud", "cloud security",
    ]),
    ("DevOps", [
        "devops", "docker", "kubernetes", "k8s", "ci/cd", "jenkins",
        "ansible", "infrastructure as code", "gitops", "containers",
        "microservices", "helm",
    ]),
    ("Security", [
        "security+", "cybersecurity", "penetration test", "pentest",
        "ethical hack", "malware", "ceh", "oscp", "cissp", "soc analyst",
        "incident response", "threat", "vulnerability", "cryptograph",
        "forensic", "red team", "blue team", "siem", "cyberwarfare",
        "detection engineering", "detectionengineering",
    ]),
    ("AI-ML", [
        "generativeai", "generative ai", "machinelearning", "machine learning",
        "deeplearning", "deep learning", "artificial intelligence",
        "languagemodel", "language model", "llm", "transformers", "langchain",
        "chatgpt", "gpt-", "promptengineering", "prompt engineering",
        "neuralnetwork", "neural network", "naturallanguageprocessing",
        "natural language processing", " nlp ", "aiengineering",
        "adversarial", "low-codeai",
    ]),
    ("Software-Architecture", [
        "architect", "distributed", "scalable", "domain-driven", "event-driven",
        "communication", "systemsthinking", "multi-tenant", "restful",
        "technologystrategy",
    ]),
    ("Linux", [
        "linux", "ubuntu", "debian", "red hat", "rhel", "fedora", "arch linux",
        "bash", "shell scripting", "command line", "unix", "kernel",
    ]),
    ("Python", [
        "python", "django", "flask", "pandas", "numpy",
    ]),
    ("Programming-Other", [
        "javascript", "java ", "c++", "c#", "golang", "rust programming",
        "programming", "coding", "software development", "algorithms",
        "data structures",
    ]),
    ("Databases", [
        "sql", "database", "postgresql", "mysql", "mongodb", "nosql",
    ]),
    ("Certifications-General", [
        "exam guide", "certification guide", "study guide", "comptia",
    ]),
    ("Hardware-Homelab", [
        "raspberry pi", "homelab", "self-hosted", "server hardware", "nas ",
    ]),
]

DEFAULT_CATEGORY = "Uncategorized"

ILLEGAL_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
MULTI_SPACE = re.compile(r"\s+")
MULTI_DASH = re.compile(r"-{2,}")


def clean_filename_as_title(stem: str) -> str:
    """Fallback: turn a messy filename stem into a readable title."""
    text = stem.replace("_", " ").replace(".", " ")
    text = re.sub(r"\b(humble\s*bundle|humblebundle)\b", "", text, flags=re.I)
    text = MULTI_SPACE.sub(" ", text).strip()
    return text.title()


PLACEHOLDER_TITLES = {
    "untitled", "untitled document", "untitled1", "document1",
    "microsoft word", "new document", "doc1", "presentation1",
}


def extract_title(pdf_path: Path) -> str:
    """Try PDF metadata first, fall back to cleaned filename."""
    try:
        reader = PdfReader(str(pdf_path))
        meta_title = (reader.metadata.title or "").strip() if reader.metadata else ""
        lowered = meta_title.lower().strip()
        if lowered.endswith(".pdf"):
            lowered = lowered[:-4].strip()
        is_placeholder = (
            not meta_title
            or len(meta_title) <= 3
            or lowered in PLACEHOLDER_TITLES
            or lowered.startswith("microsoft word -")
            or "..." in meta_title  # truncated/corrupted export artifact, e.g. "foo...bar.md"
        )
        if not is_placeholder:
            # strip a stray ".md" some Obsidian/markdown-to-PDF exporters leave in the title
            cleaned = re.sub(r"\.md$", "", meta_title, flags=re.I).strip()
            return cleaned
    except Exception:
        pass  # corrupt/encrypted/odd PDFs just fall through to filename
    return clean_filename_as_title(pdf_path.stem)


def sanitize_filename(title: str) -> str:
    """Make a title safe and consistent as a filename."""
    name = ILLEGAL_CHARS.sub("", title)
    name = MULTI_SPACE.sub(" ", name).strip()
    name = name.replace(" ", "-")
    name = MULTI_DASH.sub("-", name)
    return name


def classify(text: str) -> str:
    """Return the first matching category for the given text, else default."""
    lowered = text.lower()
    for category, keywords in CATEGORIES:
        for kw in keywords:
            if kw in lowered:
                return category
    return DEFAULT_CATEGORY


def file_hash(path: Path, chunk_size=1 << 20) -> str:
    """Hash first ~1MB — enough to distinguish real duplicates from same-titled
    different files, without hashing hundreds of full PDFs over a network mount."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read(chunk_size))
    return h.hexdigest()


def unique_path(target: Path, reserved: dict, original: Path):
    """Avoid overwriting — append -2, -3, etc. if the name's taken, UNLESS the
    colliding file is byte-identical to one already planned, in which case
    this one is flagged as a true duplicate to delete instead of keep."""
    def taken(p: Path) -> bool:
        return p.exists() or str(p) in reserved

    if not taken(target):
        reserved[str(target)] = original
        return target, False

    # Name collision — check if it's a real duplicate or just a same-titled file
    existing_original = reserved.get(str(target))
    if existing_original and existing_original.exists():
        try:
            if file_hash(existing_original) == file_hash(original):
                return target, True  # true duplicate — caller will mark for deletion
        except OSError:
            pass  # if we can't read one, fall through to renaming instead

    stem, suffix, parent = target.stem, target.suffix, target.parent
    n = 2
    while True:
        candidate = parent / f"{stem}-{n}{suffix}"
        if not taken(candidate):
            reserved[str(candidate)] = original
            return candidate, False
        n += 1


def is_junk_file(path: Path) -> bool:
    """macOS leaves these behind on any drive it's touched — not real files."""
    return path.name.startswith("._") or path.name == ".DS_Store"


def build_plan(source: Path):
    """Scan source for PDFs and build (original_path, category, new_path, title, is_dup) tuples.
    Also returns the list of macOS sidecar junk files found alongside them."""
    plan = []
    reserved = {}
    junk_files = []
    already_organized = 0
    pdfs = sorted(source.rglob("*.pdf"))
    for pdf in pdfs:
        if is_junk_file(pdf):
            junk_files.append(pdf)
            continue
        title = extract_title(pdf)
        combined_text = f"{title} {pdf.name}"
        category = classify(combined_text)
        filename = sanitize_filename(title) + ".pdf"
        target_dir = source / category
        proposed_target = target_dir / filename
        # Already sitting exactly where it belongs from a prior run — skip entirely,
        # don't re-move it or treat it as a "collision" with itself.
        if pdf.resolve() == proposed_target.resolve():
            already_organized += 1
            reserved[str(proposed_target)] = pdf
            continue
        target_path, is_dup = unique_path(proposed_target, reserved, pdf)
        plan.append((pdf, category, target_path, title, is_dup))
    if junk_files:
        print(f"Found {len(junk_files)} macOS sidecar file(s) (._*, not real PDFs)\n")
    if already_organized:
        print(f"Skipped {already_organized} file(s) already correctly organized\n")
    return plan, junk_files


def write_library_index(source: Path):
    """Full re-scan of the organized tree, so the index always reflects the
    whole library — not just whatever this particular run touched."""
    by_category = defaultdict(list)
    for pdf in sorted(source.rglob("*.pdf")):
        if is_junk_file(pdf):
            continue
        rel_parent = pdf.relative_to(source).parent
        # A category is exactly one folder below source (e.g. "Linux/Foo.pdf").
        # Anything else (loose at the root, or nested deeper) isn't organized yet.
        if str(rel_parent) == ".":
            continue
        category = rel_parent.parts[0]
        title = pdf.stem.replace("-", " ")
        by_category[category].append((title, pdf.name))

    lines = ["# PDF Library Index", ""]
    total = sum(len(v) for v in by_category.values())
    lines.append(f"Total files: {total}")
    lines.append("")
    for category in sorted(by_category.keys()):
        entries = sorted(by_category[category], key=lambda x: x[0].lower())
        lines.append(f"## {category} ({len(entries)})")
        lines.append("")
        for title, filename in entries:
            lines.append(f"- **{title}** — `{category}/{filename}`")
        lines.append("")

    index_path = source / "library-index.md"
    index_path.write_text("\n".join(lines), encoding="utf-8")
    return index_path


def main():
    parser = argparse.ArgumentParser(description="Organize and rename a folder of tech PDFs.")
    parser.add_argument("--source", required=True, help="Folder containing the PDFs")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="Print the plan, don't move anything")
    mode.add_argument("--execute", action="store_true", help="Actually move/rename files")
    args = parser.parse_args()

    source = Path(args.source).expanduser().resolve()
    if not source.is_dir():
        print(f"Not a directory: {source}")
        sys.exit(1)

    plan, junk_files = build_plan(source)
    # A file count of zero everywhere (not even already-organized ones) means
    # truly nothing to do. If build_plan skipped everything as already-organized,
    # plan/junk_files come back empty too, so check the raw scan instead.
    any_pdfs_at_all = any(True for _ in source.rglob("*.pdf"))
    if not any_pdfs_at_all:
        print("No PDFs found.")
        return

    dup_count = sum(1 for *_, is_dup in plan if is_dup)
    keep_count = len(plan) - dup_count

    if not plan and not junk_files:
        print("Nothing new to organize — library is already up to date.\n")
    else:
        print(f"Found {len(plan)} PDF(s) — {keep_count} to organize, {dup_count} true duplicate(s) to remove.\n")
        for original, category, target, title, is_dup in plan:
            if is_dup:
                print(f"[DUPLICATE - will delete] {original.name}\n{'':26}(identical to a file already going to {target.relative_to(source)})")
            else:
                rel_target = target.relative_to(source)
                print(f"[{category:22}] {original.name}\n{'':26}-> {rel_target}")
        for junk in junk_files:
            print(f"[JUNK - will delete    ] {junk.name}")

    if args.dry_run:
        if plan or junk_files:
            print("\nDry run only — nothing was moved or deleted. Re-run with --execute to apply.")
        return

    if plan or junk_files:
        print("\nMoving files...")
        for original, category, target, title, is_dup in plan:
            if is_dup:
                original.unlink()
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(original), str(target))
        for junk in junk_files:
            junk.unlink()

    index_path = write_library_index(source)
    print(f"\nDone. {keep_count} file(s) organized, {dup_count} duplicate(s) removed, {len(junk_files)} junk file(s) removed.")
    print(f"Library index written to: {index_path}")


if __name__ == "__main__":
    main()
