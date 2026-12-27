"""A small check for secrets committed by mistake. `--history` also reads every past commit.
It knows a few common shapes; it is not a substitute for a full scanner."""

import re
import subprocess
import sys

PATTERNS = {
    "private key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----\s*[A-Za-z0-9+/=]{40,}",
    "AWS access key": r"AKIA[0-9A-Z]{16}",
    "GitHub token": r"gh[pousr]_[A-Za-z0-9]{36,}",
    "Slack webhook": r"hooks\.slack\.com/services/T[A-Z0-9]{8,}/B[A-Z0-9]{8,}/[A-Za-z0-9]{20,}",
    "credential key in a file": r"BACKUPWRAP_CREDENTIAL_KEY\s*=\s*[A-Za-z0-9+/]{43}=",
    "password in a database address": r"postgres(?:ql)?://[a-z_]+:(?!\$|\{|%)[^@\s\"']{12,}@",
}


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, check=True).stdout.decode("utf-8", "replace")


def main():
    if "--history" in sys.argv:
        texts = [("history", git("log", "--all", "-p", "--no-color"))]
    else:
        texts = []
        for name in git("ls-files").splitlines():
            try:
                with open(name, encoding="utf-8") as handle:
                    texts.append((name, handle.read()))
            except (UnicodeDecodeError, OSError):
                pass
    found = [(where, what) for where, text in texts for what, pattern in PATTERNS.items() if re.search(pattern, text)]
    for where, what in found:
        print(f"{where}: looks like a {what}")
    print(f"{len(found)} possible secrets in {'the history' if '--history' in sys.argv else f'{len(texts)} files'}.")
    raise SystemExit(bool(found))


if __name__ == "__main__":
    main()
