"""Fail when a locked dependency has a licence that CLAUDE.md section 2 does not allow.

Run through `make licenses`. It reads the installed Python packages and the npm lock file.
It does not see container base images or libraries bundled inside wheels; docs/LICENSES.md
lists those.
"""

import json
import re
import sys
from importlib.metadata import Distribution, distributions
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

ALLOWED = re.compile(
    r"^(MIT|MIT-0|MIT-CMU|MIT License|Apache-2\.0|Apache Software License|BSD License|"
    r"BSD-2-Clause|BSD-3-Clause|0BSD|ISC|Zlib|PSF-2\.0|Python-2\.0|BlueOak-1\.0\.0|CC0-1\.0|"
    r"Apache-2\.0 WITH LLVM-exception)$"
)

# Not permissive, listed in docs/LICENSES.md as waiting for the owner's decision.
PENDING = {"certifi": "MPL-2.0", "pathspec": "MPL-2.0"}
# Permissive data licence that needs attribution only.
DATA_ONLY = {"caniuse-lite": "CC-BY-4.0"}


def _python_licence(dist: Distribution) -> str:
    meta = dist.metadata
    if meta.get("License-Expression"):
        return str(meta["License-Expression"])
    classifiers = [
        c.split("::")[-1].strip()
        for c in meta.get_all("Classifier", [])
        if c.startswith("License ::")
    ]
    return " OR ".join(classifiers) or str(meta.get("License") or "unknown")


def _is_allowed(expression: str) -> bool:
    """Every AND part needs at least one allowed OR alternative."""
    parts = expression.replace("(", "").replace(")", "").split(" AND ")
    return all(any(ALLOWED.match(a.strip()) for a in part.split(" OR ")) for part in parts)


def _locked() -> list[tuple[str, str]]:
    found = [(d.metadata["Name"], _python_licence(d)) for d in distributions()]
    lock = json.loads((ROOT / "services/web/package-lock.json").read_text())
    for path, info in lock["packages"].items():
        if path:
            found.append((path.split("node_modules/")[-1], str(info.get("license"))))
    return found


def main() -> int:
    """Print every disallowed dependency; return 1 if there is one."""
    bad = [
        (name, licence)
        for name, licence in _locked()
        if not _is_allowed(licence)
        and PENDING.get(name.lower()) is None
        and DATA_ONLY.get(name.lower()) != licence
    ]
    for name, licence in sorted(set(bad)):
        print(f"licence not allowed: {name}: {licence}")
    print(f"licence check: {len(set(bad))} problem(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
