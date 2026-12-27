"""Run the loopback ResearchTrace site in an isolated library without paid services."""
import argparse
import os
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mail", action="store_true", help="Allow mail settings from data/local_web/.env")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    library = root / "data" / "local_web"
    library.mkdir(parents=True, exist_ok=True)
    # Settings reads .env relative to cwd. Keep this instance independent of the
    # main checkout's provider keys, tracking database and shared budget ledger.
    os.chdir(library)
    for key in list(os.environ):
        if key.startswith("RESEARCHTRACE_"):
            del os.environ[key]
    os.environ.update(
        RESEARCHTRACE_DATA_DIR=str(library), RESEARCHTRACE_TESSDATA_DIR="../tessdata",
        RESEARCHTRACE_MODEL_ENABLED="false", RESEARCHTRACE_MODEL_NAME="",
        RESEARCHTRACE_MODEL_API_KEY="",
    )
    if not args.mail:
        os.environ["RESEARCHTRACE_MAIL_ENABLED"] = "false"
        os.environ["RESEARCHTRACE_MAIL_SMTP_PASSWORD"] = ""
    sys.path.insert(0, str(root))
    import uvicorn
    uvicorn.run("src.app:app", host="127.0.0.1", port=8010, proxy_headers=False, access_log=False)


if __name__ == "__main__":
    main()
