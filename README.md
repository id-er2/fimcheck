# fimcheck

File integrity monitoring for a folder, in one small Python file.

Take a snapshot of a directory, then ask later what changed. fimcheck
reports every file that was **added**, **changed** or **removed** since
the snapshot. The same idea host-based intrusion detection systems use
to watch critical paths, scaled down to a single command you can run
anywhere.

## Use

> **Windows:** type `python` where these examples say `python3`. The Python
> installer puts `python` and `py` on PATH, not `python3`.

```console
$ python3 fimcheck.py init /srv/www
snapshot saved to /srv/www/.fimcheck.json (412 files)

$ python3 fimcheck.py check /srv/www
~ index.html
+ shell.php
1 added, 1 changed, 0 removed
```

A clean check prints `no changes` and exits `0`. Any difference exits
`1`, so it drops straight into scripts and cron. Bad usage or a missing
snapshot exits `2`.

```console
$ python3 fimcheck.py check /srv/www --json
{
 "added": ["shell.php"],
 "changed": ["index.html"],
 "removed": [],
 "skipped": []
}
```

## How it decides

`init` walks the directory and records every regular file's relative
path, size and SHA-256 in `.fimcheck.json`. `check` scans again and
compares hashes, so a file that was edited without changing its size is
still caught, and a file that was only touched is not flagged.

- Local only. No network, and scanned files are never opened for
  writing. The only file fimcheck creates is its own snapshot.
- The snapshot keeps your `--exclude` globs, so `check` watches the
  same set you froze. `.git/` and the snapshot itself are always
  ignored. Symlinks and unreadable files are skipped with a warning on
  stderr, never silently trusted.
- `--db PATH` keeps the snapshot outside the watched folder, so a
  change to the folder cannot quietly rewrite the baseline.

## Options

```
fimcheck init DIRECTORY [--db PATH] [--exclude GLOB ...]
fimcheck check DIRECTORY [--db PATH] [--exclude GLOB ...] [--json]
```

## Requirements

Python 3.8+. No dependencies.

## Tests

```console
$ python3 -m unittest discover -s tests
```

## License

MIT, see [LICENSE](LICENSE).
