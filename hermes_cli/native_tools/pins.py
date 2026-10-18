"""Validate the pin manifest before installation can change local state."""

import json
import logging
import platform
import re
import sys
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

from .descriptors import VERSION_PATTERNS


_log = logging.getLogger(__name__)


MANIFEST = Path(__file__).with_name("pins.json")
RECORD_FIELDS = frozenset({
    "tool", "repository", "executable", "version", "os", "architecture", "url",
    "sha256", "format", "member", "runtime_dependencies", "license_url",
})


class ManifestError(ValueError):
    """Reject pins before network access or filesystem changes."""


def https_url(value):
    parts = urlsplit(value)
    return (parts.scheme == "https" and bool(parts.hostname) and not parts.username
            and not parts.password and not parts.fragment and "/latest" not in parts.path)


def safe_member(name):
    return (isinstance(name, str) and bool(name) and not name.startswith("/")
            and "\\" not in name and "\x00" not in name
            and ".." not in name.split("/") and str(PurePosixPath(name)) == name.rstrip("/"))


def validate_record(record):
    if not isinstance(record, dict) or set(record) != RECORD_FIELDS:
        raise ManifestError("invalid_record_fields")
    if any(not isinstance(v, str) or not v for k, v in record.items() if k != "runtime_dependencies"):
        raise ManifestError("invalid_record_value")
    tool = record["tool"]
    version = record["version"]
    if (tool not in VERSION_PATTERNS or record["executable"] != tool
            or not re.fullmatch(r"\d+\.\d+\.\d+", version)
            or not re.fullmatch(r"[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+", record["repository"])
            or not re.fullmatch(r"[0-9a-f]{64}", record["sha256"])
            or record["runtime_dependencies"] != []
            or record["format"] != "tar.gz"
            or (record["os"], record["architecture"]) != ("linux", "x86_64")
            or not safe_member(record["member"])):
        raise ManifestError("invalid_record_value")
    repo = record["repository"]
    url = record["url"]
    license_url = record["license_url"]
    if (not https_url(url) or not https_url(license_url)
            or not re.fullmatch(r"https://github\.com/" + re.escape(repo)
                                + r"/releases/download/v?" + re.escape(version) + r"/[^/?#]+", url)
            or not re.fullmatch(r"https://github\.com/" + re.escape(repo)
                                + r"/blob/v?" + re.escape(version) + r"/[^?#]+", license_url)):
        raise ManifestError("invalid_record_url")
    return record


def load_manifest(path=MANIFEST):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if (not isinstance(data, dict) or set(data) != {"schema_version", "core", "records"}
            or type(data["schema_version"]) is not int or data["schema_version"] != 1
            or not isinstance(data["core"], list) or not data["core"]
            or any(not isinstance(t, str) or t not in VERSION_PATTERNS for t in data["core"])
            or len(set(data["core"])) != len(data["core"])
            or not isinstance(data["records"], list)):
        raise ManifestError("invalid_manifest")
    keys = set()
    for record in data["records"]:
        validate_record(record)
        key = (record["tool"], record["os"], record["architecture"])
        if key in keys or record["tool"] not in data["core"]:
            raise ManifestError("duplicate_or_unknown_record")
        keys.add(key)
    if {key[0] for key in keys} != set(data["core"]):
        raise ManifestError("missing_core_record")
    return data


def host_platform():
    """Normalize the supported host pair for installer and registry lookup."""
    system, machine = platform.system(), platform.machine().lower()
    return ("linux" if system == "Linux" else system.lower(),
            "x86_64" if machine in {"x86_64", "amd64"} else machine)


def managed_lookup(executable):
    from hermes_constants import get_hermes_home

    manifest = load_manifest()
    pair = host_platform()
    record = next((r for r in manifest["records"]
                   if r["executable"] == executable and (r["os"], r["architecture"]) == pair), None)
    if record is None:
        return None
    return str(get_hermes_home() / "bin" / executable), record["version"]


def managed_lookup_argv(executable):
    """Build the bounded metadata helper; managed_lookup owns profile rules."""
    return [sys.executable, "-m", "hermes_cli.native_tools.pins", executable]


def _lookup_main():
    try:
        pair = managed_lookup(sys.argv[1])
    except Exception:
        # The protocol returns no private manifest or profile data on failure.
        return 2
    if pair is None:
        return 1
    sys.stdout.buffer.write(json.dumps(pair, ensure_ascii=True).encode("ascii"))
    return 0


if __name__ == "__main__":
    raise SystemExit(_lookup_main())
