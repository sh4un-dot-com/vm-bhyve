#!/usr/bin/env python3
"""Check local documentation references, example syntax and resource tables."""

import csv
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
DOCS = [ROOT / "README.md", ROOT / "CHANGELOG.md", *sorted((ROOT / "docs").rglob("*.md"))]
errors = []


def report(path, message):
    errors.append(f"{path.relative_to(ROOT)}: {message}")


def sections(path):
    """Yield prose and fenced blocks, retaining language and line number."""
    fence = None
    language = ""
    start = 1
    lines = []
    for number, line in enumerate(path.read_text().splitlines(), 1):
        match = re.match(r"^\s*(`{3,}|~{3,})([\w-]*)\s*$", line)
        if fence is None and match:
            yield "", start, "\n".join(lines)
            fence, language = match.groups()
            start, lines = number, []
        elif fence is not None and match and match.group(1).startswith(fence):
            yield language or "text", start, "\n".join(lines)
            fence = None
            start, lines = number + 1, []
        else:
            lines.append(line)
    if fence is not None:
        report(path, f"line {start}: unclosed code block")
    else:
        yield "", start, "\n".join(lines)


def anchors(prose):
    found = set(re.findall(r'<a\s+(?:id|name)="([^"]+)"', prose))
    headings = set()
    for heading in re.findall(r"^#{1,6} +(.+?)(?: +#+)?$", prose, re.MULTILINE):
        slug = re.sub(r"[^\w\s-]", "", heading.lower()).replace(" ", "-")
        anchor = slug
        index = 1
        while anchor in headings:
            anchor = f"{slug}-{index}"
            index += 1
        headings.add(anchor)
        found.add(anchor)
    return found


def configuration(path):
    settings = {}
    for line in path.read_text().splitlines():
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            settings[key] = value.strip().strip('"')
    return settings


def check_examples(path, blocks):
    for language, line, body in blocks:
        if language in ("sh", "bash"):
            result = subprocess.run(
                ["/bin/sh", "-n"], input=body, text=True, capture_output=True
            )
            if result.returncode:
                report(path, f"line {line}: invalid shell example: {result.stderr.strip()}")
        elif language == "json":
            try:
                json.loads(body)
            except ValueError as error:
                report(path, f"line {line}: invalid JSON example: {error}")


def check_links(path, prose, pages):
    # Remove inline code so argument placeholders and literal patterns are ignored.
    prose = re.sub(r"`[^`\n]+`", "", prose)
    for destination in re.findall(r"\[[^\]\n]*\]\(([^)\n]+)\)", prose):
        target = urlsplit(destination.strip("<>"))
        if target.scheme or target.netloc:
            continue
        linked = (path.parent / unquote(target.path)).resolve() if target.path else path
        if not linked.is_file() and not linked.is_dir():
            report(path, f"broken local link: {destination}")
        elif linked.suffix == ".md" and target.fragment:
            known = pages.get(linked)
            if known is None:
                known = anchors(linked.read_text())
            if unquote(target.fragment) not in known:
                report(path, f"unknown section: {destination}")


def check_resource_tables(prose):
    path = ROOT / "docs/guests.md"
    # Use the same host-filtered catalog listing as the CLI, including
    # resolver defaults. The temporary datastore excludes local overrides.
    script = """
set -e
. ./lib/vm-util
. ./lib/vm-os
. ./lib/vm-profile
. ./lib/vm-config
VM_OS_DIR="$PWD/os"
VM_EXAMPLES="$PWD/sample-templates"
vm_dir="$1"
VM_HOST_ARCH="$2"
os::list -T
"""
    catalog = {}
    with tempfile.TemporaryDirectory() as datastore:
        for arch in ("amd64", "arm64"):
            result = subprocess.run(
                ["bash", "-c", script, "catalog", datastore, arch],
                cwd=ROOT, text=True, capture_output=True,
            )
            if result.returncode:
                report(path, f"unable to read {arch} catalog: {result.stderr.strip()}")
                return
            catalog.update(
                (row["NAME"], row)
                for row in csv.DictReader(result.stdout.splitlines(), delimiter="\t")
            )
    documented = set()
    templates = set()
    section = ""
    for line in prose.splitlines():
        if line.startswith("#"):
            section = line
        if not line.startswith("| `"):
            continue
        cells = [cell.strip().strip("`") for cell in line.strip("|").split("|")]
        name = cells[0]
        if len(cells) < 5:
            continue
        if section == "### Larger guests and host capacity":
            template = ROOT / "sample-templates" / f"{name}.conf"
            if not template.is_file():
                report(path, f"unknown template in capacity table: {name}")
                continue
            expected = configuration(template)
            templates.add(name)
            sizes = [expected["cpu"], expected["memory"], expected.get("disk0_size", "20G")]
        elif section in ("### amd64 installers", "### Cloud disk images"):
            if name not in catalog:
                report(path, f"unknown catalog entry in resource table: {name}")
                continue
            expected = catalog[name]
            if name in documented:
                report(path, f"duplicate catalog entry: {name}")
            documented.add(name)
            if expected["KIND"] == "disk" and cells[1] != expected["TEMPLATE"]:
                report(path, f"cloud template differs for {name}: {cells[1]}")
            sizes = [expected["CPU"], expected["MEMORY"], expected["DISK"]]
        else:
            continue
        if cells[2:5] != sizes:
            report(path, f"resource table differs for {name}: expected {' / '.join(sizes)}")

    for name in sorted(catalog.keys() - documented):
        report(path, f"missing catalog entry: {name}")
    for template in sorted((ROOT / "sample-templates").glob("*-large.conf")):
        if template.stem not in templates:
            report(path, f"missing capacity template: {template.stem}")


blocks = {path: list(sections(path)) for path in DOCS}
prose = {
    path: "\n".join(body for language, _, body in parts if not language)
    for path, parts in blocks.items()
}
pages = {path: anchors(content) for path, content in prose.items()}
for path, content in prose.items():
    check_links(path, content, pages)
    check_examples(path, blocks[path])
check_resource_tables(prose[ROOT / "docs/guests.md"])

if errors:
    print("\n".join(errors), file=sys.stderr)
    sys.exit(1)
print(f"documentation: ok ({len(DOCS)} Markdown files)")
