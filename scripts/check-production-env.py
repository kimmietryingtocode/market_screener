"""Reject unsafe or incomplete values before a production Compose deploy."""

from __future__ import annotations

import re
import sys
from pathlib import Path


PLACEHOLDERS = {
    "replace-with-a-local-password",
    "replace-with-a-long-random-local-secret",
    "your-client-id.apps.googleusercontent.com",
    "replace-with-your-google-ai-studio-key",
    "replace-with-your-domain.example",
}
HOSTNAME = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?$")


def read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if "=" not in stripped:
            raise ValueError(f"line {line_number} is not KEY=value")
        key, value = stripped.split("=", 1)
        values[key.strip()] = value.strip().strip("\"'")
    return values


def validate(values: dict[str, str]) -> list[str]:
    errors: list[str] = []

    for key in ("POSTGRES_PASSWORD", "JWT_SECRET"):
        value = values.get(key, "")
        if not value or value in PLACEHOLDERS:
            errors.append(f"{key} must be set to a real secret")
        elif key == "POSTGRES_PASSWORD" and len(value) < 16:
            errors.append("POSTGRES_PASSWORD must be at least 16 characters")
        elif key == "JWT_SECRET" and len(value) < 32:
            errors.append("JWT_SECRET must be at least 32 characters")

    client_id = values.get("GOOGLE_CLIENT_ID", "")
    if not client_id or client_id in PLACEHOLDERS:
        errors.append("GOOGLE_CLIENT_ID must be set for production sign-in")

    hostname = values.get("SITE_ADDRESS", "")
    if not hostname or hostname in PLACEHOLDERS or ":" in hostname or not HOSTNAME.fullmatch(hostname):
        errors.append("SITE_ADDRESS must be a public DNS hostname without a port")
    elif hostname in {"localhost", "127.0.0.1"}:
        errors.append("SITE_ADDRESS must not be localhost")

    selected_provider = values.get("AI_PROVIDER", "gemini").lower()
    if selected_provider not in {"gemini", "ollama"}:
        errors.append("AI_PROVIDER must be gemini or ollama")
    if selected_provider == "gemini":
        if not (values.get("GOOGLE_API_KEY") or values.get("GEMINI_API_KEY")):
            errors.append("GOOGLE_API_KEY or GEMINI_API_KEY is required when AI_PROVIDER=gemini")
        if values.get("AI_GEMINI_DATA_POLICY", "public_only").lower() != "public_only":
            errors.append("Gemini production data policy must remain public_only")

    try:
        dimensions = int(values.get("GEMINI_EMBEDDING_DIMENSIONS", "768"))
        if dimensions != 768:
            errors.append("GEMINI_EMBEDDING_DIMENSIONS must be 768 for the current pgvector schema")
    except ValueError:
        errors.append("GEMINI_EMBEDDING_DIMENSIONS must be an integer")

    return errors


def main(argv: list[str] | None = None) -> int:
    path = Path((argv or sys.argv[1:])[0] if (argv or sys.argv[1:]) else ".env")
    try:
        errors = validate(read_env(path))
    except OSError as exc:
        print(f"production environment could not be read: {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"production environment is invalid: {exc}", file=sys.stderr)
        return 2

    if errors:
        print("Production environment check failed:", file=sys.stderr)
        for error in errors:
            print(f"- {error}", file=sys.stderr)
        return 1

    print("Production environment check passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
