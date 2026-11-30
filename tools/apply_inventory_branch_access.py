#!/usr/bin/env python3
"""Three-way branch user access merge into the actual local Inventory working tree.

Does not require git repository history. Aborts without edits on any conflict.
"""
import argparse
import ast
import difflib
from datetime import datetime
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

FILES = ['backend/apps/accounts/permissions.py', 'backend/apps/common/branch_access.py', 'backend/apps/common/permissions.py', 'backend/apps/inventory/permissions.py', 'backend/apps/inventory/tenant_adjustments.py', 'backend/apps/inventory/views.py', 'frontend/src/features/inventory/RackFormPage.jsx', 'frontend/src/features/inventory/RackListPage.jsx', 'frontend/src/lib/auth.js', 'frontend/src/lib/branchAccess.js', 'frontend/src/lib/branchDatabase.js']
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SOURCES = HERE / 'branch_access_sources'

parser = argparse.ArgumentParser()
parser.add_argument('--check', action='store_true', help='Preview only; do not write files')
args = parser.parse_args()

merged = {}
problems = []
for rel in FILES:
    ours = ROOT / rel
    before = SOURCES / 'base' / rel
    after = SOURCES / 'target' / rel
    if not ours.is_file():
        problems.append(f'{rel}: missing local file')
        continue
    if not before.is_file() or not after.is_file():
        problems.append(f'{rel}: merge reference file missing')
        continue
    original = ours.read_bytes()
    base = before.read_bytes()
    wanted = after.read_bytes()
    if original == wanted or base == wanted:
        merged[rel] = original
        continue
    if original == base:
        result = wanted
    else:
        # Merge *both* sides relative to the same earlier Inventory(8) source.
        # Unlike `git apply`, this tolerates later edits outside the changed
        # code blocks (e.g. the Updated By audit viewset imports and methods).
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            current = tmp/'current'; ancestor=tmp/'ancestor'; incoming=tmp/'incoming'
            current.write_bytes(original)
            ancestor.write_bytes(base)
            incoming.write_bytes(wanted)
            proc = subprocess.run(
                ['git','merge-file','-p','--diff3',str(current),str(ancestor),str(incoming)],
                stdout=subprocess.PIPE,stderr=subprocess.PIPE,
            )
            if proc.returncode:
                # Safely resolve *only* additive import conflicts; later audit
                # patches often append another exception in the same line.
                import re
                text_conflicts = proc.stdout.decode('utf-8-sig', errors='replace')
                conflict = re.compile(r'(?m)^<<<<<<<[^\n]*\n(.*?)^\|\|\|\|\|\|\|[^\n]*\n(.*?)^=======$\n(.*?)^>>>>>>>[^\n]*\n', re.S | re.M)
                count = 0
                def join_imports(match):
                    global count
                    left, ancestor, right = (x.strip() for x in match.groups())
                    prefix = 'from rest_framework.exceptions import '
                    if not all(part.startswith(prefix) and '\n' not in part for part in (left, ancestor, right)):
                        return match.group(0)
                    orig_names = [v.strip() for v in ancestor[len(prefix):].split(',')]
                    left_names = [v.strip() for v in left[len(prefix):].split(',')]
                    right_names = [v.strip() for v in right[len(prefix):].split(',')]
                    if not set(orig_names).issubset(left_names) or not set(orig_names).issubset(right_names):
                        return match.group(0)
                    names = list(left_names)
                    for item in right_names:
                        if item not in names:names.append(item)
                    count += 1
                    return prefix + ', '.join(names) + '\n'
                resolved = conflict.sub(join_imports, text_conflicts)
                if not count or '<<<<<<<' in resolved or '>>>>>>>' in resolved:
                    problems.append(f'{rel}: overlapping edits requiring your current file; no files modified.')
                    continue
                result = resolved.encode('utf-8')
            else:
                result = proc.stdout
    if rel.endswith('.py'):
        try:
            ast.parse(result.decode('utf-8-sig'), filename=rel)
        except (SyntaxError,UnicodeError) as ex:
            problems.append(f'{rel}: merged Python syntax error: {ex}')
            continue
    if rel.endswith(('.jsx','.js')):
        # Do not strip BOM or otherwise normalize the whole local file.
        if b'<<<<<<<' in result or b'>>>>>>>' in result:
            problems.append(f'{rel}: unresolved conflict markers')
            continue
    merged[rel] = result

if problems:
    print('Merge check failed; NOTHING was modified:')
    for error in problems:print('  - '+error)
    print('For a conflicting file, export that *current* file and it can be merged safely.')
    sys.exit(1)
changed = [rel for rel in FILES if (ROOT/rel).read_bytes() != merged[rel]]
if not changed:
    print('Branch-user access fix is already applied; no changes necessary.')
    sys.exit(0)
print('Clean three-way merge. Files needing an update:')
for rel in changed: print('  '+rel)
if args.check:
    print('DRY RUN: no local source files were modified.')
    sys.exit(0)

backup = HERE / ('branch_access_backup_' + datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
try:
    for rel in changed:
        dest=backup/rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT/rel,dest)
    for rel in changed:
        path = ROOT/rel
        temp=path.with_name(path.name+'.branch_access_tmp')
        temp.write_bytes(merged[rel]);temp.replace(path)
except Exception as exc:
    for rel in changed:
        saved=backup/rel
        if saved.is_file():shutil.copy2(saved,ROOT/rel)
    sys.exit(f'Installation failed; original files restored: {exc}')
print('Applied branch-user access fix successfully.')
print('Backups:',backup)
print('Rebuild backend and frontend, then re-login as the branch user.')
