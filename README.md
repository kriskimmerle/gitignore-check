# gitignore-check

**Smart .gitignore validator.**

Auto-detects your project type (Python, Node, Go, Rust, Java, Ruby, C#, Swift), checks for missing patterns, and finds tracked files that should be ignored. Answers two questions: "is my .gitignore complete?" and "am I tracking anything I shouldn't be?"

```
Project: /path/to/myapp
Types:   python
Gitignore: found (11 patterns)

Missing (critical) — 1
  ✗ .env — Environment variables (may contain secrets)

Missing (recommended) — 2
  ⚠ .venv/ — Virtual environment
  ⚠ venv/ — Virtual environment

Tracked files that should be ignored — 3
  ✗ __pycache__/utils.pyc — Python cache directory
  ✗ .env — Environment file (may contain secrets)
  ⚠ .DS_Store — macOS metadata
```

Zero dependencies. Stdlib only. Single file.

## Install

```bash
curl -o gitignore-check https://raw.githubusercontent.com/kriskimmerle/gitignore-check/main/gitignore_check.py
chmod +x gitignore-check
```

## Usage

### Check current project

```bash
gitignore-check
gitignore-check /path/to/project
```

### Show all findings (including optional)

```bash
gitignore-check -v
```

### CI mode

```bash
# Exit 1 if critical patterns missing or bad files tracked
gitignore-check --check
```

### Auto-fix

```bash
# Show what to add
gitignore-check --fix

# Append directly to .gitignore
gitignore-check --fix >> .gitignore
```

### JSON output

```bash
gitignore-check --format json
```

## What it detects

### Project types (auto-detected)

| Type | Detected by |
|------|------------|
| Python | `pyproject.toml`, `requirements.txt`, `setup.py`, `*.py` |
| Node.js | `package.json`, `tsconfig.json`, `*.ts` |
| Go | `go.mod`, `*.go` |
| Rust | `Cargo.toml`, `*.rs` |
| Java | `pom.xml`, `build.gradle`, `*.java` |
| Ruby | `Gemfile`, `*.rb` |
| C# | `*.csproj`, `*.sln` |
| Swift | `Package.swift`, `*.xcodeproj` |

### Missing pattern severity

| Severity | Examples | Meaning |
|----------|---------|---------|
| 🔴 Critical | `.env`, `__pycache__/`, `node_modules/`, `target/` | Must have. Security risk or massive bloat. |
| 🟡 Recommended | `.venv/`, `dist/`, `.DS_Store`, `.idea/` | Should have. Common pain point. |
| ℹ️ Optional | `*.swp`, `.coverage`, `Thumbs.db` | Nice to have. |

### Tracked file checks

Finds files already committed that shouldn't be:
- `.env` files (secrets!)
- `__pycache__/`, `*.pyc` (bytecode)
- `node_modules/` (dependencies)
- `.DS_Store`, `Thumbs.db` (OS metadata)
- `*.class` (compiled Java)
- IDE settings (`.idea/`, `.vscode/`)
- Editor swap files (`*.swp`, `*~`)

## CI/CD integration

### GitHub Actions

```yaml
name: Gitignore Check
on: pull_request

jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Check .gitignore
        run: python gitignore_check.py --check
```

## Options

| Flag | Description |
|------|-------------|
| `--check` | CI mode: exit 1 on critical issues |
| `--fix` | Output suggested additions (pipe to .gitignore) |
| `-v, --verbose` | Show all findings including optional |
| `--format text\|json\|fix` | Output format |
| `--no-tracked` | Skip tracked file check (faster) |
| `--no-color` | Disable colored output |

## Requirements

- Python 3.7+
- Git (optional, for tracked file checks)
- Zero dependencies (stdlib only)

## License

MIT
