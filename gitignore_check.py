#!/usr/bin/env python3
"""gitignore-check — Smart .gitignore validator.

Auto-detect project type, check for missing .gitignore patterns,
and find tracked files that should be ignored.

Zero dependencies (stdlib only). Single file.

Usage:
    gitignore-check
    gitignore-check /path/to/project
    gitignore-check --check              # CI mode
    gitignore-check --format json
    gitignore-check --fix                # Show suggested additions
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Optional


__version__ = "1.0.0"
PROG = "gitignore-check"


# ── Project type detection ────────────────────────────────────────────────────

class ProjectType(Enum):
    PYTHON = "python"
    NODE = "node"
    GO = "go"
    RUST = "rust"
    JAVA = "java"
    RUBY = "ruby"
    CSHARP = "csharp"
    SWIFT = "swift"
    GENERIC = "generic"


# Signals for detecting project types
TYPE_SIGNALS: dict[ProjectType, list[str]] = {
    ProjectType.PYTHON: [
        "setup.py", "setup.cfg", "pyproject.toml", "requirements.txt",
        "Pipfile", "poetry.lock", "tox.ini", "*.py",
    ],
    ProjectType.NODE: [
        "package.json", "package-lock.json", "yarn.lock", "pnpm-lock.yaml",
        "tsconfig.json", "*.ts", "*.tsx", "*.jsx",
    ],
    ProjectType.GO: [
        "go.mod", "go.sum", "*.go",
    ],
    ProjectType.RUST: [
        "Cargo.toml", "Cargo.lock", "*.rs",
    ],
    ProjectType.JAVA: [
        "pom.xml", "build.gradle", "build.gradle.kts", "*.java",
        "gradlew", "mvnw",
    ],
    ProjectType.RUBY: [
        "Gemfile", "Gemfile.lock", "Rakefile", "*.rb", "*.gemspec",
    ],
    ProjectType.CSHARP: [
        "*.csproj", "*.sln", "*.cs", "nuget.config",
    ],
    ProjectType.SWIFT: [
        "Package.swift", "*.swift", "*.xcodeproj", "*.xcworkspace",
    ],
}

# Essential gitignore patterns per project type
# Each entry: (pattern, description, severity)
ESSENTIAL_PATTERNS: dict[ProjectType, list[tuple[str, str, str]]] = {
    ProjectType.PYTHON: [
        ("__pycache__/", "Python bytecode cache", "error"),
        ("*.pyc", "Compiled Python files", "error"),
        ("*.pyo", "Optimized Python files", "warning"),
        (".env", "Environment variables (may contain secrets)", "error"),
        ("*.egg-info/", "Package build metadata", "warning"),
        ("dist/", "Distribution packages", "warning"),
        ("build/", "Build output", "warning"),
        (".venv/", "Virtual environment", "warning"),
        ("venv/", "Virtual environment", "warning"),
        (".mypy_cache/", "Mypy type checker cache", "info"),
        (".pytest_cache/", "Pytest cache", "info"),
        (".ruff_cache/", "Ruff linter cache", "info"),
        ("*.egg", "Python egg files", "info"),
        (".tox/", "Tox testing environments", "info"),
        ("htmlcov/", "Coverage HTML reports", "info"),
        (".coverage", "Coverage data file", "info"),
    ],
    ProjectType.NODE: [
        ("node_modules/", "Installed dependencies", "error"),
        (".env", "Environment variables (may contain secrets)", "error"),
        ("dist/", "Build output", "warning"),
        ("build/", "Build output", "warning"),
        (".next/", "Next.js build cache", "warning"),
        ("coverage/", "Test coverage output", "info"),
        (".cache/", "Various caches", "info"),
        ("*.tsbuildinfo", "TypeScript build info", "info"),
        (".eslintcache", "ESLint cache", "info"),
    ],
    ProjectType.GO: [
        ("*.exe", "Compiled binaries", "warning"),
        ("*.test", "Test binaries", "warning"),
        ("*.out", "Output files", "info"),
        ("vendor/", "Vendored dependencies (if using modules)", "info"),
    ],
    ProjectType.RUST: [
        ("target/", "Build output", "error"),
        ("*.pdb", "Debug symbols", "info"),
    ],
    ProjectType.JAVA: [
        ("target/", "Maven build output", "error"),
        ("build/", "Gradle build output", "error"),
        ("*.class", "Compiled Java files", "error"),
        ("*.jar", "Java archives", "warning"),
        ("*.war", "Web archives", "warning"),
        (".gradle/", "Gradle cache", "warning"),
        (".idea/", "IntelliJ IDE settings", "warning"),
        ("*.iml", "IntelliJ module files", "warning"),
    ],
    ProjectType.RUBY: [
        ("vendor/bundle/", "Bundled gems", "warning"),
        (".bundle/", "Bundle config", "warning"),
        ("coverage/", "Test coverage", "info"),
        ("tmp/", "Temporary files", "info"),
    ],
    ProjectType.CSHARP: [
        ("bin/", "Build output", "error"),
        ("obj/", "Intermediate build files", "error"),
        ("*.user", "User-specific settings", "warning"),
        (".vs/", "Visual Studio settings", "warning"),
        ("packages/", "NuGet packages", "warning"),
    ],
    ProjectType.SWIFT: [
        (".build/", "Swift Package Manager build", "error"),
        ("DerivedData/", "Xcode derived data", "warning"),
        ("*.xcuserdata", "Xcode user data", "warning"),
        ("Pods/", "CocoaPods", "warning"),
    ],
    ProjectType.GENERIC: [],
}

# Universal patterns every project should have
UNIVERSAL_PATTERNS = [
    (".DS_Store", "macOS Finder metadata", "warning"),
    ("Thumbs.db", "Windows thumbnail cache", "info"),
    ("*.swp", "Vim swap files", "info"),
    ("*.swo", "Vim swap files", "info"),
    ("*~", "Editor backup files", "info"),
    (".idea/", "JetBrains IDE settings", "info"),
    (".vscode/", "VS Code settings", "info"),
]


# ── Gitignore parsing ─────────────────────────────────────────────────────────

def parse_gitignore(content: str) -> set[str]:
    """Parse .gitignore content into a set of patterns."""
    patterns = set()
    for line in content.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        patterns.add(line)
    return patterns


def pattern_matches(gitignore_patterns: set[str], target: str) -> bool:
    """Check if a target pattern is covered by existing gitignore patterns.

    This does fuzzy matching — e.g., *.pyc covers __pycache__/*.pyc,
    and __pycache__/ implicitly covers __pycache__/*.pyc.
    """
    target_clean = target.rstrip("/")

    for pat in gitignore_patterns:
        pat_clean = pat.rstrip("/")

        # Exact match
        if pat_clean == target_clean:
            return True

        # Pattern with trailing / matches target with trailing /
        if pat.endswith("/") and target.endswith("/") and pat_clean == target_clean:
            return True

        # *.ext matches *.ext patterns
        if pat.startswith("*.") and target.startswith("*."):
            if pat == target:
                return True

        # __pycache__/ covers *.pyc (roughly)
        if target == "*.pyc" and "__pycache__/" in gitignore_patterns:
            return True
        if target == "*.pyc" and "__pycache__" in gitignore_patterns:
            return True

        # Broader wildcards
        if pat == "*" + target_clean.lstrip("*"):
            return True

        # Negation patterns
        if pat.startswith("!"):
            continue

    return False


# ── Git tracked file analysis ─────────────────────────────────────────────────

@dataclass
class TrackedIssue:
    """A file that's tracked but probably shouldn't be."""
    path: str
    reason: str
    severity: str = "warning"


TRACKED_FILE_CHECKS = [
    # (pattern_fn, reason, severity)
    (lambda p: p.endswith(".pyc"), "Compiled Python bytecode", "error"),
    (lambda p: "/__pycache__/" in p or p.startswith("__pycache__/"), "Python cache directory", "error"),
    (lambda p: p == ".env" or p.endswith("/.env"), "Environment file (may contain secrets)", "error"),
    (lambda p: p.endswith(".DS_Store"), "macOS metadata", "warning"),
    (lambda p: "node_modules/" in p, "Node.js dependencies", "error"),
    (lambda p: p.endswith(".class"), "Compiled Java class", "error"),
    (lambda p: p.endswith(".egg-info") or "/.egg-info/" in p, "Python egg metadata", "warning"),
    (lambda p: p.endswith(".swp") or p.endswith(".swo"), "Editor swap file", "warning"),
    (lambda p: p.endswith("~"), "Editor backup file", "warning"),
    (lambda p: "/.idea/" in p or p.startswith(".idea/"), "IDE settings", "info"),
    (lambda p: "/.vscode/" in p or p.startswith(".vscode/"), "IDE settings", "info"),
    (lambda p: p == "Thumbs.db" or p.endswith("/Thumbs.db"), "Windows metadata", "info"),
    (lambda p: p.endswith(".log") and "vendor" not in p, "Log file", "info"),
]


def get_tracked_files(project_dir: str) -> list[str]:
    """Get list of git-tracked files."""
    try:
        result = subprocess.run(
            ["git", "ls-files"],
            capture_output=True, text=True, timeout=10,
            cwd=project_dir,
        )
        if result.returncode != 0:
            return []
        return [f for f in result.stdout.strip().split("\n") if f]
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return []


def check_tracked_files(project_dir: str) -> list[TrackedIssue]:
    """Find tracked files that should probably be ignored."""
    tracked = get_tracked_files(project_dir)
    issues = []

    for filepath in tracked:
        for check_fn, reason, severity in TRACKED_FILE_CHECKS:
            if check_fn(filepath):
                issues.append(TrackedIssue(
                    path=filepath,
                    reason=reason,
                    severity=severity,
                ))
                break  # One match per file

    return issues


# ── Main analysis ─────────────────────────────────────────────────────────────

@dataclass
class MissingPattern:
    """A gitignore pattern that's missing."""
    pattern: str
    description: str
    severity: str       # error, warning, info
    project_type: str   # Which project type needs it


@dataclass
class AnalysisResult:
    """Full analysis result."""
    project_dir: str
    has_gitignore: bool
    is_git_repo: bool
    detected_types: list[ProjectType]
    existing_patterns: set[str]
    missing_patterns: list[MissingPattern]
    tracked_issues: list[TrackedIssue]
    suggestions: list[str]       # Lines to add to .gitignore


def detect_project_types(project_dir: str) -> list[ProjectType]:
    """Detect project types based on files present."""
    detected = []
    path = Path(project_dir)

    for ptype, signals in TYPE_SIGNALS.items():
        for signal in signals:
            if signal.startswith("*."):
                # Glob pattern
                if list(path.glob(signal)):
                    detected.append(ptype)
                    break
            else:
                if (path / signal).exists():
                    detected.append(ptype)
                    break

    if not detected:
        detected.append(ProjectType.GENERIC)

    return detected


def analyze(project_dir: str) -> AnalysisResult:
    """Run full gitignore analysis."""
    path = Path(project_dir)

    # Check if git repo
    is_git_repo = (path / ".git").exists()

    # Check for .gitignore
    gitignore_path = path / ".gitignore"
    has_gitignore = gitignore_path.exists()

    existing_patterns: set[str] = set()
    if has_gitignore:
        existing_patterns = parse_gitignore(gitignore_path.read_text(encoding="utf-8"))

    # Detect project types
    detected_types = detect_project_types(project_dir)

    # Check for missing patterns
    missing = []

    # Universal patterns
    for pattern, desc, severity in UNIVERSAL_PATTERNS:
        if not pattern_matches(existing_patterns, pattern):
            missing.append(MissingPattern(
                pattern=pattern,
                description=desc,
                severity=severity,
                project_type="universal",
            ))

    # Type-specific patterns
    for ptype in detected_types:
        for pattern, desc, severity in ESSENTIAL_PATTERNS.get(ptype, []):
            if not pattern_matches(existing_patterns, pattern):
                missing.append(MissingPattern(
                    pattern=pattern,
                    description=desc,
                    severity=severity,
                    project_type=ptype.value,
                ))

    # Check tracked files
    tracked_issues = []
    if is_git_repo:
        tracked_issues = check_tracked_files(project_dir)

    # Build suggestions
    suggestions = []
    if missing:
        seen = set()
        for m in sorted(missing, key=lambda x: ({"error": 0, "warning": 1, "info": 2}[x.severity], x.pattern)):
            if m.pattern not in seen:
                suggestions.append(m.pattern)
                seen.add(m.pattern)

    return AnalysisResult(
        project_dir=project_dir,
        has_gitignore=has_gitignore,
        is_git_repo=is_git_repo,
        detected_types=detected_types,
        existing_patterns=existing_patterns,
        missing_patterns=missing,
        tracked_issues=tracked_issues,
        suggestions=suggestions,
    )


# ── Output formatting ─────────────────────────────────────────────────────────

USE_COLOR = sys.stdout.isatty()

def _c(code: str, text: str) -> str:
    if not USE_COLOR:
        return text
    return f"\033[{code}m{text}\033[0m"

def green(t: str) -> str: return _c("32", t)
def red(t: str) -> str: return _c("31", t)
def yellow(t: str) -> str: return _c("33", t)
def cyan(t: str) -> str: return _c("36", t)
def bold(t: str) -> str: return _c("1", t)
def dim(t: str) -> str: return _c("2", t)


SEV_DISPLAY = {
    "error": (red("✗"), "error"),
    "warning": (yellow("⚠"), "warning"),
    "info": (dim("ℹ"), "info"),
}


def format_text(result: AnalysisResult, verbose: bool = False,
                show_fix: bool = False) -> str:
    lines = []
    lines.append(bold(f"{PROG} v{__version__}"))
    lines.append("")

    # Project info
    types_str = ", ".join(cyan(t.value) for t in result.detected_types)
    lines.append(f"Project: {bold(result.project_dir)}")
    lines.append(f"Types:   {types_str}")
    lines.append(f"Gitignore: {'found' if result.has_gitignore else red('MISSING')}")
    if result.has_gitignore:
        lines.append(f"Patterns: {len(result.existing_patterns)}")
    lines.append("")

    if not result.has_gitignore:
        lines.append(red(bold("⚠ No .gitignore file found!")))
        lines.append(red("  Every project should have a .gitignore."))
        lines.append("")

    # Missing patterns
    errors = [m for m in result.missing_patterns if m.severity == "error"]
    warnings = [m for m in result.missing_patterns if m.severity == "warning"]
    infos = [m for m in result.missing_patterns if m.severity == "info"]

    if errors:
        lines.append(red(bold(f"Missing (critical) — {len(errors)}")))
        lines.append(red("─" * 55))
        for m in errors:
            lines.append(f"  {red('✗')} {bold(m.pattern)} {dim(f'— {m.description}')}")
        lines.append("")

    if warnings:
        lines.append(yellow(bold(f"Missing (recommended) — {len(warnings)}")))
        lines.append(yellow("─" * 55))
        for m in warnings:
            lines.append(f"  {yellow('⚠')} {bold(m.pattern)} {dim(f'— {m.description}')}")
        lines.append("")

    if verbose and infos:
        lines.append(dim(f"Missing (optional) — {len(infos)}"))
        lines.append(dim("─" * 55))
        for m in infos:
            lines.append(f"  {dim('ℹ')} {m.pattern} {dim(f'— {m.description}')}")
        lines.append("")

    # Tracked file issues
    if result.tracked_issues:
        lines.append(red(bold(f"Tracked files that should be ignored — {len(result.tracked_issues)}")))
        lines.append(red("─" * 55))
        for issue in result.tracked_issues[:20]:
            sev_icon, _ = SEV_DISPLAY[issue.severity]
            lines.append(f"  {sev_icon} {bold(issue.path)} {dim(f'— {issue.reason}')}")
        if len(result.tracked_issues) > 20:
            lines.append(f"  {dim(f'... and {len(result.tracked_issues) - 20} more')}")
        lines.append("")

    # Fix suggestions
    if show_fix and result.suggestions:
        lines.append(cyan(bold("Suggested additions to .gitignore:")))
        lines.append(cyan("─" * 55))
        lines.append("")
        for pattern in result.suggestions:
            lines.append(f"  {pattern}")
        lines.append("")
        lines.append(dim("Copy these to your .gitignore, or run:"))
        lines.append(dim(f"  {PROG} --fix >> .gitignore"))
        lines.append("")

    # Summary
    lines.append(dim("─" * 55))
    total_missing = len(result.missing_patterns)
    total_tracked = len(result.tracked_issues)
    problem_count = len(errors) + total_tracked

    parts = []
    if errors: parts.append(red(f"✗ {len(errors)} critical"))
    if warnings: parts.append(yellow(f"⚠ {len(warnings)} recommended"))
    if infos: parts.append(dim(f"ℹ {len(infos)} optional"))
    if total_tracked: parts.append(red(f"📁 {total_tracked} tracked"))

    if not parts:
        lines.append(green("✓ .gitignore looks complete"))
    else:
        lines.append(f"Issues: {', '.join(parts)}")

    if problem_count == 0 and not warnings:
        lines.append(green("Your .gitignore is in great shape ✓"))
    elif problem_count == 0:
        lines.append(yellow("Minor improvements suggested"))
    else:
        lines.append(red(f"{problem_count} issue{'s' if problem_count != 1 else ''} to fix"))

    return "\n".join(lines)


def format_json(result: AnalysisResult) -> str:
    data = {
        "version": __version__,
        "project_dir": result.project_dir,
        "has_gitignore": result.has_gitignore,
        "is_git_repo": result.is_git_repo,
        "detected_types": [t.value for t in result.detected_types],
        "existing_patterns": sorted(result.existing_patterns),
        "missing_patterns": [
            {
                "pattern": m.pattern,
                "description": m.description,
                "severity": m.severity,
                "project_type": m.project_type,
            }
            for m in result.missing_patterns
        ],
        "tracked_issues": [
            {
                "path": t.path,
                "reason": t.reason,
                "severity": t.severity,
            }
            for t in result.tracked_issues
        ],
        "suggestions": result.suggestions,
        "summary": {
            "missing_critical": sum(1 for m in result.missing_patterns if m.severity == "error"),
            "missing_recommended": sum(1 for m in result.missing_patterns if m.severity == "warning"),
            "missing_optional": sum(1 for m in result.missing_patterns if m.severity == "info"),
            "tracked_issues": len(result.tracked_issues),
        },
    }
    return json.dumps(data, indent=2)


def format_fix(result: AnalysisResult) -> str:
    """Output just the suggested patterns (for >> .gitignore)."""
    if not result.suggestions:
        return ""

    lines = []
    lines.append(f"# Added by {PROG}")
    for pattern in result.suggestions:
        lines.append(pattern)
    return "\n".join(lines)


# ── Main ──────────────────────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description="Smart .gitignore validator. Detect missing patterns and tracked files that should be ignored.",
        epilog=(
            "Examples:\n"
            "  %(prog)s                          Check current directory\n"
            "  %(prog)s /path/to/project          Check specific project\n"
            "  %(prog)s --check                   CI mode (exit 1 on issues)\n"
            "  %(prog)s --fix                     Show suggested additions\n"
            "  %(prog)s --fix >> .gitignore        Append suggestions to .gitignore\n"
            "  %(prog)s --format json              JSON output\n"
            "  %(prog)s -v                         Show all findings including optional\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    parser.add_argument(
        "project", nargs="?", default=".",
        help="Project directory to check (default: current)"
    )
    parser.add_argument(
        "--format", choices=["text", "json", "fix"], default="text",
        help="Output format (default: text)"
    )
    parser.add_argument(
        "--fix", action="store_true",
        help="Output suggested .gitignore additions (append-friendly)"
    )
    parser.add_argument(
        "--check", action="store_true",
        help="CI mode: exit 1 if critical issues found"
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true",
        help="Show all findings including optional/info"
    )
    parser.add_argument(
        "--no-tracked", action="store_true",
        help="Skip checking tracked files (faster, no git needed)"
    )
    parser.add_argument(
        "--no-color", action="store_true",
        help="Disable colored output"
    )

    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    return parser


def main(argv: list[str] | None = None) -> int:
    global USE_COLOR

    parser = build_parser()
    args = parser.parse_args(argv)

    if args.no_color:
        USE_COLOR = False

    project_dir = os.path.abspath(args.project)
    if not os.path.isdir(project_dir):
        print(f"Error: Not a directory: {project_dir}", file=sys.stderr)
        return 1

    # Analyze
    result = analyze(project_dir)

    if args.no_tracked:
        result.tracked_issues = []

    # Output
    if args.fix or args.format == "fix":
        output = format_fix(result)
        if output:
            print(output)
        return 0

    if args.format == "json":
        print(format_json(result))
    else:
        print(format_text(result, verbose=args.verbose, show_fix=not args.check))

    # CI mode
    critical = sum(1 for m in result.missing_patterns if m.severity == "error")
    tracked = len(result.tracked_issues)

    if args.check and (critical > 0 or tracked > 0 or not result.has_gitignore):
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
