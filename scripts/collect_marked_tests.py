#!/usr/bin/env python3
"""
Scan tests under tests/unit for pytest markers that indicate integration/e2e/performance/stress/slow
and print the file path and test function/class names that appear to have those markers.
This is a heuristic scanner (searches for decorator patterns and module-level pytestmark assignments).
"""
import os
import re
import ast
import sys

ROOT = os.path.join(os.path.dirname(__file__), '..')
TEST_ROOT = os.path.join(ROOT, 'tests', 'unit')
MARKERS = ['integration', 'e2e', 'performance', 'stress', 'slow']

pattern_decorator = re.compile(r"@(?:pytest\.)?mark\.(%s)\b|@(?:mark\.)?(%s)\b" % ("|".join(MARKERS), "|".join(MARKERS)))
pattern_pytestmark = re.compile(r"pytestmark\s*=\s*(?:pytest\.mark\.)?(%s)" % ("|".join(MARKERS)))
pattern_any_marker = re.compile(r"pytest\.mark\.(%s)\b|mark\.(%s)\b" % ("|".join(MARKERS), "|".join(MARKERS)))

results = []

for dirpath, dirnames, filenames in os.walk(TEST_ROOT):
    for fn in filenames:
        if not fn.endswith('.py'):
            continue
        path = os.path.join(dirpath, fn)
        try:
            txt = open(path, 'r', encoding='utf-8').read()
        except Exception:
            continue
        found_markers = set()
        # quick textual checks
        if pattern_decorator.search(txt) or pattern_pytestmark.search(txt) or pattern_any_marker.search(txt):
            # parse AST to collect test functions/classes
            try:
                tree = ast.parse(txt)
            except Exception:
                tree = None
            names = []
            if tree is not None:
                for node in tree.body:
                    # functions
                    if isinstance(node, ast.FunctionDef) and node.name.startswith('test_'):
                        names.append(node.name)
                    if isinstance(node, ast.ClassDef) and node.name.startswith('Test'):
                        names.append(node.name)
            # fallback: if no AST-identified names, just report file
            if not names:
                names = ['<module>']

            # find which markers appear in text
            for m in MARKERS:
                if re.search(r"\b(mark\.|pytest\.mark\.)%s\b" % m, txt):
                    found_markers.add(m)
                if re.search(r"pytestmark\s*=\s*(?:\[.*%s.*\]|.*%s.*)" % (m, m), txt):
                    found_markers.add(m)
            if found_markers:
                results.append((path, sorted(list(found_markers)), names))

# print results
if not results:
    print('No marker usages found in tests/unit (integration/e2e/performance/stress/slow).')
else:
    for path, markers, names in results:
        print(path)
        print('  markers:', ','.join(markers))
        for n in names:
            print('   -', n)

# Additional scan: look for pytest.param(..., marks=pytest.mark.<marker>) patterns
param_pattern = re.compile(r"pytest\.param\([^)]*marks\s*=\s*(?:pytest\.mark\.)?(%s)" % ("|".join(MARKERS)))

param_results = []
for dirpath, dirnames, filenames in os.walk(TEST_ROOT):
    for fn in filenames:
        if not fn.endswith('.py'):
            continue
        path = os.path.join(dirpath, fn)
        try:
            txt = open(path, 'r', encoding='utf-8').read()
        except Exception:
            continue
        for m in MARKERS:
            if re.search(r"pytest\.param\([^)]*marks\s*=\s*(?:pytest\.mark\.)?%s" % m, txt):
                # find all matching lines
                for i, line in enumerate(txt.splitlines(), 1):
                    if re.search(r"pytest\.param\([^)]*marks\s*=\s*(?:pytest\.mark\.)?%s" % m, line):
                        param_results.append((path, i, m, line.strip()))

if param_results:
    print('\nParametrized items with markers found:')
    for p in param_results:
        print(f"{p[0]}:{p[1]} -> marker={p[2]} line='{p[3]}'")

# Exit
sys.exit(0)
