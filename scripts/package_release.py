"""Make a source-only release without local environments, credentials or private review notes."""
import hashlib
import json
import os
import re
import stat
import sys
import tempfile
import zipfile
from contextlib import ExitStack
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INCLUDE_ROOT = {'README.md','LICENSE','pyproject.toml','run.command','.gitignore','AGENTS.md'}
DOCS = {'sanad.png','workbench.png','ARCHITECTURE.md','EXPERIMENTS.md','DETAIL_CHECKS.md','MARKET_FIT.md','RECRUITER_DEMO.md','RESEARCH_BRIEF.md','REVIEW_ROUNDS.md','CORE_REVIEW_V03.md','EVALUATION_REVIEW_V03.md','SECURITY_REVIEW_V03.md','UI_REVIEW_V03.md','FINE_UI_REVIEW_V04.md','SELECTOR_REVIEW.md','SELECTOR_RUN_V04.md'}
DATA = {'build_fixture.py','README.md','corpus.json','evaluation.json','challenge.json','detail_checks.tsv','detail_regression.tsv','detail_depth.tsv','detail_context.tsv','detail_followup.tsv','detail_transfer.tsv','detail_scenarios.tsv','quality-gates.json','selector_judgments.json'}
POLICY_FILES = {
    'museum': {'corpus.json', 'questions.tsv'},
    'radio': {'corpus.json', 'questions.tsv'},
    'observatory': {'book.json', 'cases.json'},
    'theatre': {'book.json', 'cases.json'},
}
STATIC = {'index.html','app.js','style.css'}
ARTIFACTS = {'experiments.json','ui-v03-qa.json','ui-v04-qa.json','ui-provenance-qa.json','evaluation.json','local-model-diagnostics.json','local-model-smoke.json','ui-smoke.json','ui-critique-rounds.json','ui-extension-qa.json','release-verification.json'}
SECRET = re.compile(r'(?:sk-[A-Za-z0-9]{24,}|github_pat_[A-Za-z0-9_]{30,}|AKIA[A-Z0-9]{16}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----)')


def selected_files():
    for path in sorted(ROOT.rglob('*')):
        relative = path.relative_to(ROOT)
        if any(part in {'__pycache__','.venv','.git','.ruff_cache','.pytest_cache'} for part in relative.parts):
            continue
        if path.is_symlink() or not path.is_file():
            continue
        parts = relative.parts
        direct = len(parts) == 2 and not path.name.startswith('.')
        code = direct and ((parts[0] in {'sanad','tests'} and path.suffix == '.py') or (parts[0] == 'scripts' and path.name in {'verify.sh','package_release.py','browser_review.mjs'}))
        listed = direct and ((parts[0] == 'docs' and path.name in DOCS) or (parts[0] == 'data' and path.name in DATA) or (parts[0] == 'artifacts' and path.name in ARTIFACTS))
        static = len(parts) == 3 and parts[:2] == ('sanad','static') and path.name in STATIC
        policy_fixture = (len(parts) == 3 and parts[0] == 'data'
                          and path.name in POLICY_FILES.get(parts[1], ()))
        browser_test = len(parts) == 3 and parts[:2] == ('tests', 'browser') and path.name in {'fine_contracts.mjs', 'regression_v03.mjs'}
        selector_artifact = len(parts) == 3 and parts[:2] == ('artifacts', 'selector-v04-public') and path.name in {'plan.json', 'report.json'}
        if code or listed or static or policy_fixture or browser_test or selector_artifact or str(relative) in INCLUDE_ROOT or str(relative) in {'.github/workflows/checks.yml', '.github/workflows/verify.yml'}:
            yield path, relative


def read_source(relative: Path) -> tuple[bytes, int]:
    """Open every path component relative to a directory descriptor without symlinks."""
    if relative.is_absolute() or any(part in {'', '.', '..'} for part in relative.parts):
        raise ValueError('Invalid relative release input')
    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    with ExitStack() as stack:
        descriptor = os.open(ROOT, directory_flags)
        stack.callback(os.close, descriptor)
        for part in relative.parts[:-1]:
            descriptor = os.open(part, directory_flags, dir_fd=descriptor)
            stack.callback(os.close, descriptor)
        source_fd = os.open(relative.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=descriptor)
        stream = stack.enter_context(os.fdopen(source_fd, 'rb'))
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode):
            raise ValueError('Release inputs must be regular files')
        raw = stream.read(10_000_001)
        after = os.fstat(stream.fileno())
        if len(raw) > 10_000_000 or len(raw) != before.st_size or (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise ValueError('Release input is oversized or changed while reading')
        return raw, 0o755 if before.st_mode & 0o111 else 0o644


def package(output: Path):
    if output.is_symlink():
        raise ValueError('Release output must not be a symbolic link')
    output = output.resolve()
    if output.suffix.lower() != '.zip':
        raise ValueError('Release output must have a .zip suffix')
    entries = []
    for path, relative in selected_files():
        if output == path.resolve():
            raise ValueError('Release output must not overwrite an included source')
        raw, mode = read_source(relative)
        if SECRET.search(raw.decode('utf-8', errors='ignore')):
            raise ValueError(f'Potential credential pattern found in {relative}; inspect before release')
        entries.append((path,relative,raw,mode))
    manifest = {'format':1,'note':'Reviewed project source and selected synthetic reports only. Environment folders, model weights, browser images/video and unlisted notes are excluded. Credential-pattern scanning is supplemental, not a guarantee. Hashes detect accidental changes; they are not signatures.','files':[{ 'path':str(rel),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)} for _,rel,raw,_mode in entries]}
    output.parent.mkdir(parents=True,exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(dir=output.parent, suffix='.tmp')
    os.close(descriptor)
    temporary = Path(temporary_name)
    try:
        with zipfile.ZipFile(temporary,'w',zipfile.ZIP_DEFLATED) as archive:
            for _path,relative,raw,mode in entries:
                info = zipfile.ZipInfo(f'sanad-evidence-lab/{relative}')
                info.create_system = 3
                info.external_attr = (stat.S_IFREG | mode) << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(info,raw)
            archive.writestr('sanad-evidence-lab/RELEASE_MANIFEST.json',json.dumps(manifest,indent=2)+'\n')
        if any(read_source(relative) != (raw, mode) for _path, relative, raw, mode in entries):
            raise ValueError('Source files changed during packaging; retry from a stable snapshot')
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    print(json.dumps({'archive':str(output),'files':len(entries),'bytes':output.stat().st_size,'sha256':hashlib.sha256(output.read_bytes()).hexdigest()},indent=2))


if __name__ == '__main__':
    package(Path(sys.argv[1]) if len(sys.argv)>1 else ROOT.parent/'sanad-evidence-lab-v0.4.0.zip')
