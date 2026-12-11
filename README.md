# ZIP Handoff Check

An archive can open cleanly and still be the wrong delivery. Check that a ZIP contains the exact files your teammate, CI job, or coding agent was promised. No extraction, execution, dependencies, or account.

## Try it in 30 seconds

Requires Python 3.11+. Run from this repository:

```sh
python -c "from zipfile import ZipFile; z=ZipFile('demo.zip','w'); z.writestr('ui/index.html','<h1>Demo</h1>'); z.writestr('REPORT.md','# Demo'); z.close()"
python handoffcheck.py demo.zip --require ui/index.html --require REPORT.md
python handoffcheck.py demo.zip --require ui/index.html --require DEPLOY.md
```

The first check exits `0`. The second reports `DEPLOY.md` as missing and exits `1`. Use `python3` if that is the command on your machine.

Add `--sha256 HEX` to compare the archive with an expected fingerprint obtained independently from a trusted sender or release channel. An observed hash is not a signature or proof of origin.

## What it checks

- Exact, case-sensitive paths. A case mismatch or extra wrapper folder may yield a hint, never a pass.
- Each required entry is a unique regular file whose bytes can be read and pass ZIP CRC and size checks. Stored and deflated members are supported.
- JSON reports the observed archive fingerprint and a SHA-256 for each successful entry. Use `--max-mib` to change the combined uncompressed read budget for required entries (default: 64 MiB).

| Exit | Meaning |
| --- | --- |
| 0 | All requested checks passed |
| 1 | A required entry failed or the expected hash did not match |
| 2 | Archive could not be opened or arguments were invalid |

A pass is limited to the requested checks. It is not a security review, a software test, or proof that anything has deployed. `unzip -t` checks ZIP integrity without knowing the expected paths; [zipship-audit](https://github.com/KanadeK/zipship-audit) addresses filename portability. Use them alongside this check where appropriate.

## Contribute

Run `python -m unittest -v`. The tests generate synthetic archives and exercise the actual CLI. Small, synthetic examples of handoff mistakes are welcome in Issues. Please do not share production archives, credentials, or personal data.

MIT licensed.
