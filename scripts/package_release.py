"""Build and independently verify the clean distributable source archive MemoraX_Final_Verified.zip."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import tempfile
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
ARCHIVE_NAME = "MemoraX_Final_Verified.zip"
MANIFEST_NAME = "ARCHIVE_MANIFEST.txt"

EXCLUDED_DIRS = {
    "node_modules",
    ".next",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".git",
    "test-results",
    "playwright-report",
    "out",
    "coverage",
    "pgdata",
}

EXCLUDED_FILE_NAMES = {
    ".env",
    ".env.local",
    ".env.production",
    ".env.development",
    "ARCHIVE_MANIFEST.txt",
    ARCHIVE_NAME,
}

EXCLUDED_SUFFIXES = (
    ".sqlite",
    ".sqlite-shm",
    ".sqlite-wal",
    ".sqlite-journal",
    ".sqlite3",
    ".db",
    ".pyc",
    ".pyo",
    ".log",
    ".zip",
    ".tsbuildinfo",
    ".pem",
)

SECRET_PATTERNS = [
    ("gemini_key", re.compile(r"AIzaSy[0-9A-Za-z_-]{20,}")),
    ("vertex_express_key", re.compile(r"AQ\.Ab[0-9A-Za-z_-]{20,}")),
    ("live_workspace_key", re.compile(r"mx_[0-9A-Za-z_-]{24,}")),
    ("private_key_block", re.compile(r"BEGIN (?:RSA |EC )?PRIVATE KEY")),
]

REQUIRED_ARCHIVE_PATHS = [
    "README.md",
    "CLAUDE.md",
    "DEVELOPMENT_PLAN.md",
    "FINAL_AUDIT.md",
    ".env.example",
    "docker-compose.yml",
    "render.yaml",
    "backend/Dockerfile",
    "backend/requirements.txt",
    "backend/requirements-dev.txt",
    "backend/alembic.ini",
    "backend/app/main.py",
    "backend/app/evaluation/dataset.py",
    "backend/app/evaluation/runner.py",
    "backend/app/evaluation/baseline.py",
    "backend/reports/benchmark_latest.json",
    "backend/reports/benchmark_latest.csv",
    "frontend/package.json",
    "frontend/package-lock.json",
    "frontend/.env.example",
    "frontend/vercel.json",
    "frontend/playwright.config.ts",
    "frontend/e2e/memorax.spec.ts",
    "frontend/src/app/page.tsx",
    "frontend/src/lib/api-client.ts",
]


def _should_exclude(rel_path: Path) -> bool:
    for part in rel_path.parts:
        if part in EXCLUDED_DIRS:
            return True
    name = rel_path.name
    if name in EXCLUDED_FILE_NAMES:
        return True
    if name.startswith(".env.") and name != ".env.example":
        return True
    if name.endswith(EXCLUDED_SUFFIXES):
        return True
    return False


def build_and_verify() -> None:
    archive_path = REPO_ROOT / ARCHIVE_NAME
    manifest_path = REPO_ROOT / MANIFEST_NAME
    if archive_path.exists():
        archive_path.unlink()

    included_files: list[Path] = []
    for root, dirs, files in os.walk(REPO_ROOT):
        rel_root = Path(root).relative_to(REPO_ROOT)
        dirs[:] = sorted(d for d in dirs if d not in EXCLUDED_DIRS)
        for fname in sorted(files):
            rel = rel_root / fname if rel_root != Path(".") else Path(fname)
            if not _should_exclude(rel):
                included_files.append(rel)

    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel in included_files:
            zf.write(REPO_ROOT / rel, arcname=rel.as_posix())

    # Inspect archive listing & check exclusions + required files + secret scan
    with zipfile.ZipFile(archive_path, "r") as zf:
        names = set(zf.namelist())
        for req in REQUIRED_ARCHIVE_PATHS:
            if req not in names:
                raise RuntimeError(f"Missing required path in archive: {req}")
        for forbidden_dir in ("node_modules/", ".next/", ".venv/", ".git/", "__pycache__/"):
            bad = [n for n in names if forbidden_dir in n]
            if bad:
                raise RuntimeError(f"Forbidden directory leaked into archive: {bad[:3]}")
        for n in names:
            if n.endswith("/.env") or n == ".env" or n.endswith(".env.local") or n.endswith(".sqlite"):
                raise RuntimeError(f"Sensitive/DB file leaked into archive: {n}")

        # Secret scan across extracted content in a temporary directory
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            zf.extractall(tmp)
            for rel_name in sorted(names):
                p = tmp / rel_name
                if not p.is_file() or p.suffix in (".png", ".jpg", ".ico", ".woff2"):
                    continue
                text = p.read_text(encoding="utf-8", errors="ignore")
                for label, pattern in SECRET_PATTERNS:
                    if pattern.search(text):
                        raise RuntimeError(f"Secret pattern {label} detected in {rel_name}")

    sha256 = hashlib.sha256(archive_path.read_bytes()).hexdigest()
    size_bytes = archive_path.stat().st_size

    manifest_lines = [
        f"Archive: {ARCHIVE_NAME}",
        f"SizeBytes: {size_bytes}",
        f"SHA256: {sha256}",
        f"FileCount: {len(included_files)}",
        "---",
        *[rel.as_posix() for rel in included_files],
    ]
    manifest_path.write_text("\n".join(manifest_lines) + "\n", encoding="utf-8")
    print(f"ARCHIVE_OK path={archive_path} size={size_bytes} files={len(included_files)} sha256={sha256}")


if __name__ == "__main__":
    build_and_verify()
