# /// script
# requires-python = ">=3.10"
# dependencies = ["tree-sitter==0.25.2", "tree-sitter-rust==0.24.2"]
# ///
"""Reproduce wakeframe-source.csv from the root of the 89b998ca8 Git archive."""

import csv
import json
import os
import re
import subprocess
import sys
from collections import Counter, defaultdict
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory

from tree_sitter import Language, Parser, Query, QueryCursor
import tree_sitter_rust

SHARED, EXAMPLE, SUPPORT, TEST, INTEGRATION = range(5)
HARNESS = {
    "wakeframe-mcp-fixtures", "wakeframe-native-qualification", "wakeframe-simulation",
    "wakeframe-supervisor-tests", "wakeframe-test-harness", "wakeframe-verification",
}
# One-based lines of conditional pattern fields unsupported by this grammar.
FIELDS = {
    "wakeframe-controller/src/service_config.rs": [1402, 1404, 1622, 1629],
    "wakeframe-service-transport/src/server/serving.rs": [134],
}
# Whole gated statements in macro token trees. Keep mixed lines with their caller.
MACRO_RANGES = {
    "engine-bin/src/claude.rs": [(261, 262), (320, 321)],
    "engine-bin/src/native_control_fixture/mod.rs": [(1310, 1311), (1312, 1313)],
    "engine-bin/src/pi.rs": [(194, 197)],
    "wakeframe-service-protocol/src/remote_failure_encoding.rs": [(38, 48), (372, 382)],
    "wakeframe-service-transport/src/server/serving.rs": [(180, 180), (181, 181), (186, 186)],
}

language = Language(tree_sitter_rust.language())
parser = Parser(language)
query = Query(language, "(attribute_item) @attr (inner_attribute_item) @inner (mod_item) @mod")
trivia = {"attribute_item", "line_comment", "block_comment"}


def fixture(name):
    return name in {"fixtures", "test-support"} or name.endswith("-fixtures")


@cache
def gate(attr):
    """Match the cfg forms in this snapshot. Leave platform and runtime gates open."""
    attr = re.sub(r"\s+", "", attr)
    if re.match(r"#\[(?:tokio::)?test\b", attr):
        return TEST
    if not re.match(r"#!?\[cfg\(", attr):
        return SHARED
    expr = attr[attr.index("(") + 1:-2]
    if expr.startswith("not(") or 'not(feature=' in expr:
        return SHARED
    if expr == "test" or (expr.startswith("all(") and "test" in expr[4:-1].split(",")):
        return TEST
    if any(fixture(f) for f in re.findall(r'feature="(.*?)"', expr)):
        return SUPPORT
    return SHARED


def parse(path):
    key = str(path.relative_to("crates"))
    lines = path.read_bytes().splitlines(keepends=True)
    spans, children = [], []
    for first, last in MACRO_RANGES.get(key, []) + [(n, n + 1) for n in FIELDS.get(key, [])]:
        kind = gate(lines[first - 1].decode().split("]")[0] + "]")
        assert kind in {TEST, SUPPORT}
        spans.append((first - 1, last - 1, kind))
    for line in FIELDS.get(key, []):
        lines[line - 1] = b"\n"
    tree = parser.parse(b"".join(lines))
    assert not tree.root_node.has_error, path
    nodes = QueryCursor(query).captures(tree.root_node)
    inner = max((gate(n.text.decode()) for n in nodes.get("inner", [])), default=SHARED)
    for node in nodes.get("attr", []):
        kind = gate(node.text.decode())
        if kind == SHARED:
            continue
        start, end = node, node
        prev = node.prev_named_sibling
        while prev and prev.type in trivia:
            if prev.type == "attribute_item":
                start = prev
            prev = prev.prev_named_sibling
        while end.type in trivia:
            end = end.next_named_sibling
        if node.parent.type in {"match_arm", "field_initializer", "shorthand_field_initializer"}:
            end = node.parent
        spans.append((start.start_point.row, end.end_point.row, kind))
    for node in nodes.get("mod", []):
        if node.child_by_field_name("body") is not None:
            continue
        parents, explicit = [], None
        prev = node.prev_named_sibling
        while prev and prev.type in trivia:
            if m := re.fullmatch(r'#\[path\s*=\s*"([^"]+)"\]', prev.text.decode()):
                explicit = m[1]
            prev = prev.prev_named_sibling
        parent = node.parent
        while parent:
            if parent.type == "mod_item":
                parents.append(parent.child_by_field_name("name").text.decode())
            parent = parent.parent
        name = node.child_by_field_name("name").text.decode()
        children.append((node.start_point.row, name, explicit, parents[::-1]))
    return inner, spans, children


def tokei(directory):
    output = subprocess.check_output(["tokei", "--no-ignore", "-t", "Rust", directory, "-o", "json"])
    return {Path(r["name"]): r["stats"]["code"] for r in json.loads(output)["Rust"]["reports"]}


@cache
def walk(path, context, root=False):
    inner, spans, children = parsed[path]
    context = max(context, inner)
    reached[path].add(context)
    base = path.parent if root or path.name == "mod.rs" else path.with_suffix("")
    for row, name, explicit, parents in children:
        inherited = max([context] + [kind for s, e, kind in spans if s <= row <= e])
        directory = base.joinpath(*parents)
        if explicit:
            child = Path(os.path.normpath((directory if parents else path.parent) / explicit))
        else:
            options = [directory / (name + ".rs"), directory / name / "mod.rs"]
            child, = [p for p in options if p in parsed]
        walk(child, inherited, explicit is not None)


def classify():
    for package in workspace["packages"]:
        for target in package["targets"]:
            kind = target["kind"][0]
            if kind == "test":
                context = INTEGRATION
            elif package["name"] in HARNESS or any(map(fixture, target.get("required-features", []))):
                context = SUPPORT
            elif kind in {"example", "custom-build"}:
                context = EXAMPLE
            else:
                context = SHARED
            walk(Path(target["src_path"]).relative_to(Path.cwd()), context, True)
    # Also reached by include! in wakeframe-supervisor-tests.
    walk(Path("crates/wakeframe-provider/test-support/paused_probe.rs"), SUPPORT, True)
    assert reached.keys() == counts.keys()


def measure(tmp):
    # Count successive prefixes to preserve Tokei's lexical state across boundaries.
    segments = defaultdict(list)
    totals = defaultdict(Counter)
    for idx, (path, size) in enumerate(counts.items()):
        main = min(reached[path])
        if path.parts[2] == "tests":
            assert main >= TEST
            main = INTEGRATION
        spans = [(s, e, k) for s, e, k in parsed[path][1] if k > main]
        if not spans:
            totals[path][main] = size
            continue
        lines = path.read_bytes().splitlines(keepends=True)
        kinds = [main] * len(lines)
        for start, end, category in spans:
            for i in range(start, end + 1):
                kinds[i] = max(kinds[i], category)
        for end, category in enumerate(kinds, 1):
            if end == len(lines) or category != kinds[end]:
                prefix = tmp / f"{idx}-{end}.rs"
                prefix.write_bytes(b"".join(lines[:end]))
                segments[path].append((prefix, category))
    prefixes = tokei(tmp)
    for path, parts in segments.items():
        previous = 0
        for prefix, category in parts:
            assert prefixes[prefix] >= previous
            totals[path][category] += prefixes[prefix] - previous
            previous = prefixes[prefix]
    groups = defaultdict(Counter)
    for path, size in counts.items():
        assert sum(totals[path].values()) == size, path
        groups[path.parts[1]].update(totals[path])
        groups["TOTAL"].update(totals[path])
    return groups


if __name__ == "__main__":
    workspace = json.loads(subprocess.check_output([
        "cargo", "metadata", "--locked", "--offline", "--no-deps", "--format-version", "1"
    ]))
    counts = tokei("crates")
    assert (len(counts), sum(counts.values())) == (3987, 1730047), "Check revision and Tokei version"
    parsed = {path: parse(path) for path in counts}
    reached = defaultdict(set)
    classify()
    with TemporaryDirectory() as scratch:
        groups = measure(Path(scratch))
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["package", "application_and_shared", "examples_and_build_scripts",
                     "test_support_and_qualification", "test_gated", "integration_tests", "total"])
    for package, row in sorted(groups.items()):
        writer.writerow([package, *(row[i] for i in range(5)), sum(row.values())])
