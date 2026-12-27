"""Interactive first-time setup for the cloud instance. Does not send mail."""
import getpass
import os
import re
import sys
import tempfile
from email.headerregistry import Address
from pathlib import Path


CONFIG = Path("/opt/researchtrace/shared/runtime.env")


def prepare(existing, host, port, sender, password):
    for line in existing.splitlines():
        key, _, value = line.partition("=")
        value = value.strip().strip("'\"")
        if (key == "RESEARCHTRACE_MAIL_SMTP_PASSWORD" and value) or (
                key == "RESEARCHTRACE_MAIL_ENABLED" and value.lower() == "true"):
            raise ValueError("Mail already configured. Use the rotation procedure.")
    if port not in ("465", "587") or not re.fullmatch(r"[A-Za-z0-9.-]+", host):
        raise ValueError("Check the SMTP hostname and port.")
    if not re.fullmatch(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+", sender) or not Address(addr_spec=sender).domain:
        raise ValueError("Enter a sender email address.")
    if not password or not password.isprintable() or any(c in password for c in "'\\"):
        raise ValueError("Unsupported authorization code format.")
    fields = dict(ENABLED="true", SMTP_HOST=host, SMTP_PORT=port,
                  SMTP_SECURITY="ssl" if port == "465" else "starttls",
                  SMTP_USER=sender, SMTP_PASSWORD=password, FROM=sender)
    base = [line for line in existing.splitlines() if not line.startswith("RESEARCHTRACE_MAIL_")]
    return "\n".join(base + [f"RESEARCHTRACE_MAIL_{k}='{v}'" for k, v in fields.items()]) + "\n"


def main():
    if not sys.stdin.isatty() or os.geteuid() != 0:
        sys.exit("Run interactively with sudo.")
    original = CONFIG.read_text(encoding="utf-8")
    try:
        updated = prepare(original, input("SMTP host: ").strip(), input("Port [465]: ").strip() or "465",
                          input("Sender email (also login): ").strip(),
                          getpass.getpass("SMTP authorization code (hidden): "))
    except ValueError as exc:
        sys.exit(str(exc))
    save(original, updated)
    print("Mail configuration saved. Recreate the app container before subscribing.")


def save(original, updated):
    with tempfile.NamedTemporaryFile(dir=CONFIG.parent, mode="w", encoding="utf-8", delete=False) as out:
        staged = Path(out.name)
    try:
        staged.write_text(updated, encoding="utf-8")
        if CONFIG.read_text(encoding="utf-8") != original:
            sys.exit("Runtime configuration changed. No update made.")
        os.replace(staged, CONFIG)
    finally:
        staged.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
