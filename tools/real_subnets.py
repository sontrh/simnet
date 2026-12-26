"""Run the chain code of three mainnet subnets on simnet, as they publish it.

    python tools/real_subnets.py

Fetches a few files from each team's public repository at a fixed commit into a temporary folder and
runs examples/real_subnets/ against them. This executes their code: read it first, or run it in a container.
"""

import pathlib
import sys
import tempfile
import urllib.request

import pytest

SUBNETS = {  # repository, commit: files
    ("cadmindai/cadmind-einstein", "815fa5021406740d672a5cec5f247f1d0076e4e9"):
        ["cadmind_einstein/__init__.py", "cadmind_einstein/chain.py"],
    ("Ayoshiss/sentinel-subnet", "3adcda8a6c47e3bc07e3962b5535f2d37c4db88a"):
        ["sentinel/__init__.py", "sentinel/chain.py", "sentinel/registry.py"],
    ("RADiant-subnet/RADiant-subnet", "4ec01ceb84bda9cf2780f3c029aa22e7590a44d7"):
        ["chain/__init__.py", "chain/weights.py"],
}
TESTS = pathlib.Path(__file__).resolve().parent.parent / "examples" / "real_subnets"


def fetch(repository: str, commit: str, name: str) -> bytes:
    """The file as the team published it. GitHub refuses a request now and then; jsDelivr serves the same commit."""
    try:
        url = f"https://raw.githubusercontent.com/{repository}/{commit}/{name}"
        with urllib.request.urlopen(url, timeout=30) as response:
            return response.read()
    except OSError:
        url = f"https://cdn.jsdelivr.net/gh/{repository}@{commit}/{name}"
        with urllib.request.urlopen(url, timeout=30) as response:
            return response.read()


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="simnet-real-") as folder:
        for (repository, commit), files in SUBNETS.items():
            root = pathlib.Path(folder, repository.replace("/", "-"))
            for name in files:
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(fetch(repository, commit, name))
            print(f"{repository} at {commit[:7]}: {', '.join(files)}")
            sys.path.insert(0, str(root))
        return int(pytest.main(["-v", "-p", "no:cacheprovider", "--rootdir", str(TESTS), str(TESTS)]))


if __name__ == "__main__":
    sys.exit(main())
