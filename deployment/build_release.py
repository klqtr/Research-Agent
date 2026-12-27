"""Package the current ResearchTrace worktree for a Linux server."""

import argparse
import hashlib
from pathlib import Path
import re
from shutil import copyfileobj
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
DEPLOYMENT = ROOT / "deployment"
FILES = (
    "Dockerfile", "docker-compose.yml", ".env.example", "judge_web.py", "requirements.in",
    "verify_wheelhouse.py", "configure-model.sh", "nginx/policy.conf", "nginx/judge.conf", "nginx/http.conf",
    "nginx/https.conf", "configure_mail.py",
)
SAMPLE_HASHES = {
    "data/papers/1706.03762v1.pdf": "0a9bff1be3575cf9fe26a4a3d3a9175bc791ecec90de8b9deba4cff75d2b9476",
    "data/papers/1706.03762v7.pdf": "bdfaa68d8984f0dc02beaca527b76f207d99b666d31d1da728ee0728182df697",
    "data/papers/1810.04805v2.pdf": "5692a5514787a8c6727b4ff3b726a3385798bc68e12138d1d4af83947e2acf6e",
    "data/tessdata/eng.traineddata": "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2",
}


def digest(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def make_release(archive_path: Path) -> None:
    files = {name: DEPLOYMENT / name for name in FILES}
    files["LICENSE"] = ROOT / "LICENSE"
    for path in sorted((ROOT / "src").rglob("*")):
        if path.is_file() and path.suffix in {".py", ".html", ".js", ".css"}:
            files[path.relative_to(ROOT).as_posix()] = path

    for name, expected in SAMPLE_HASHES.items():
        path = ROOT / name
        if digest(path) != expected:
            raise ValueError(f"Demo input changed: {name}")
        files[f"samples/{path.name}"] = path

    checksums = [f"{digest(path)}  {name}" for name, path in sorted(files.items())]
    ignore = "*\n!Dockerfile\n!requirements.linux-amd64.lock\n!judge_web.py\n!src\n!src/**\n!wheelhouse\n!wheelhouse/**\n"
    checksums.append(f"{hashlib.sha256(ignore.encode()).hexdigest()}  .dockerignore")
    with ZipFile(archive_path, "x", compression=ZIP_DEFLATED, compresslevel=3) as archive:
        for name, path in sorted(files.items()):
            info = ZipInfo.from_file(path, name)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            info.compress_type = ZIP_DEFLATED
            with path.open("rb") as source, archive.open(info, "w") as output:
                copyfileobj(source, output)
        archive.writestr(".dockerignore", ignore)
        archive.writestr("SHA256SUMS", "\n".join(checksums) + "\n")
    print(f"{digest(archive_path)}  {archive_path.name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    options = parser.parse_args()
    if not re.fullmatch(r"researchtrace-[a-z0-9-]+\.zip", options.archive.name):
        parser.error("Use a release filename like researchtrace-20261117-01.zip.")
    make_release(options.archive)
