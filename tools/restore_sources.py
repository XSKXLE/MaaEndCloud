"""Reconstruct the three pinned source trees in a fresh checkout."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def restore(name, revision, destination):
    print(f"正在还原 {name} {revision['tag']}", flush=True)
    subprocess.run([
        'git', 'clone', '--branch', revision['tag'], '--depth=1', '--sparse',
        '--filter=blob:none', revision['url'], destination,
    ], check=True)
    git = ['git', '-C', destination]
    actual = subprocess.check_output([*git, 'rev-parse', 'HEAD'], text=True).strip()
    if actual != revision['commit']:
        raise SystemExit(f"{name} 版本不符，预期 {revision['commit']}，实际 {actual}")
    subprocess.run([*git, 'sparse-checkout', 'set', *revision['paths']], check=True)
    if 'submodule' in revision:
        subprocess.run([*git, 'submodule', 'update', '--init', '--', revision['submodule']], check=True)
    shutil.copytree(ROOT / 'overrides' / name, destination, dirs_exist_ok=True)


def main():
    sources = ROOT / 'sources'
    if sources.exists():
        raise SystemExit('sources 已存在。请在新的仓库副本中还原，以保留现有源码和修改。')
    revisions = json.loads((ROOT / 'upstream.json').read_text())
    for folder in ('build', 'outputs', 'dependencies'):
        (ROOT / folder).mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / 'build') as scratch:
        staged = Path(scratch) / 'sources'
        staged.mkdir()
        for name, revision in revisions.items():
            restore(name, revision, staged / name)
        staged.rename(sources)
    print(f'源码已还原到 {sources}')


if __name__ == '__main__':
    main()
