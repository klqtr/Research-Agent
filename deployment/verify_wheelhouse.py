"""Verify staged wheels against the original PyPI release and write a pip hash lock."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from email import message_from_bytes
import hashlib
import json
from pathlib import Path
import re
import time
from urllib.error import URLError
from urllib.request import urlopen
from zipfile import ZipFile


def distribution_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def package_metadata(filename: Path) -> tuple[str, str]:
    with ZipFile(filename) as wheel:
        metadata, = [entry for entry in wheel.namelist() if entry.endswith(".dist-info/METADATA")]
        message = message_from_bytes(wheel.read(metadata))
        return distribution_name(message["Name"]), message["Version"]


def official_files(name: str, version: str) -> dict:
    if not re.fullmatch(r"[a-z0-9-]+", name) or not re.fullmatch(r"[a-zA-Z0-9.+!_-]+", version):
        raise ValueError(f"Unexpected wheel metadata: {name} {version}")
    url = f"https://pypi.org/pypi/{name}/{version}/json"
    for attempt in range(3):
        try:
            with urlopen(url, timeout=12) as response:
                return {item["filename"]: item for item in json.load(response)["urls"]}
        except (OSError, URLError):
            if attempt == 2:
                raise
            time.sleep(1 + attempt)
    raise AssertionError("unreachable")


def verify(wheel: Path) -> tuple[str, str, str]:
    package, version = package_metadata(wheel)
    expected_file = official_files(package, version).get(wheel.name)
    with wheel.open("rb") as data:
        sha = hashlib.file_digest(data, "sha256").hexdigest()
    if not expected_file or expected_file["yanked"] or expected_file["digests"]["sha256"] != sha:
        raise ValueError(f"The published PyPI hash does not match a current release: {wheel.name}")
    print(f"Verified {wheel.name}", flush=True)
    return package, version, sha


def write_lock(wheelhouse: Path, requirements: Path, lock: Path) -> None:
    wheels = sorted(wheelhouse.glob("*.whl"))
    if not wheels:
        raise ValueError("No wheels found")
    with ThreadPoolExecutor(max_workers=6) as executor:
        entries = list(executor.map(verify, wheels))
    versions = {name: version for name, version, _ in entries}
    if len(versions) != len(entries):
        raise ValueError("Keep exactly one Linux wheel per distribution")
    for line in requirements.read_text(encoding="utf-8").splitlines():
        package, version = line.split("==", 1)
        if versions.get(distribution_name(package)) != version:
            raise ValueError(f"Missing required distribution {line}")
    with lock.open("x", encoding="utf-8", newline="\n") as output:
        for name, version, sha in sorted(entries):
            output.write(f"{name}=={version} --hash=sha256:{sha}\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheelhouse", type=Path)
    parser.add_argument("requirements", type=Path)
    parser.add_argument("lock", type=Path)
    args = parser.parse_args()
    write_lock(args.wheelhouse, args.requirements, args.lock)
