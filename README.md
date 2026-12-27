# git-digest

A small, dependency-free CLI that summarizes commit activity across a directory
of git repositories. Point it at a folder of projects (a `Projects/` tree, a
workspace, a monorepo of checkouts) and get a readable digest for a status
update, release notes, or a weekly review.

Requires only **Python 3.10+** and **git**.

## Usage

```
git-digest [PATH] [options]
```

```
git-digest ~/Projects --since "7 days ago" --stats
git-digest . --since 2026-01-01 --format markdown --group day
git-digest . --author rozodru --dirty --all-branches
```

### Options

| Option | Description |
| --- | --- |
| `PATH` | Root directory to scan (default: `.`) |
| `-s, --since DATE` | Start date in git syntax (`7 days ago`, `2026-01-01`), or `all` (default: `30 days ago`) |
| `-u, --until DATE` | End date in git syntax (default: now) |
| `-a, --author PATTERN` | Filter commits by author regex |
| `-b, --branch REF` | Branch or ref to inspect (default: `HEAD`) |
| `-A, --all-branches` | Inspect all refs |
| `--merges` | Include merge commits (excluded by default) |
| `-f, --format {text,markdown}` | Output format (default: `text`) |
| `-g, --group {repo,day}` | Group commits by repository or by date (default: `repo`) |
| `--stats` | Include insertion/deletion counts |
| `--dirty` | Flag repositories with uncommitted changes |
| `-d, --depth N` | Maximum directory depth to descend (default: `3`) |
| `--skip DIR` | Extra directory name to skip (repeatable) |
| `--max-commits N` | Limit commits shown per repository (`0` = unlimited); useful in trees containing very large repos |
| `--timeout SECONDS` | Per-repository git command timeout (default: `30`, `0` = unlimited) |

Repository discovery stops at each `.git` directory or file (so git worktrees
and submodules are recognized) and does not descend into a repository that was
already found, avoiding double-counted commits. Common noise directories such
as `node_modules`, `target`, `build`, `dist`, and hidden directories are skipped.
If one repository errors or times out, the rest of the digest is still produced
and the problem is reported inline for that repository.

## Example output

```
Git digest for /home/rozo/Projects
Window: since 30 days ago

mastui  [+312/-98]
  2025-07-31  rozodru              removed duplicate format_time, fixed unsafe unwrap() calls

rzwm  [+45/-12, dirty]
  2025-07-29  rozodru              fix workspace switching on multi-monitor setups
  (uncommitted changes)

----------------------------------------------------------------------
Total: 2 commits across 2 repositories, +357/-110
```

With `--format markdown`, the same digest is emitted as Markdown with `##`
headings and bullet lists, ready to paste into a changelog or issue.

## Install

No build step. Either run `./git-digest` directly, or install it on your `PATH`:

```sh
make install PREFIX=$HOME/.local
```

## Tests

```sh
make test
```

The test suite creates temporary git repositories and exercises discovery,
date and author filtering, grouping, stats, merges, dirty detection, and both
output formats.
