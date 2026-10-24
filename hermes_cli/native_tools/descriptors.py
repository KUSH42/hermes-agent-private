"""Descriptor contracts; consumer specs own capability payload adapters."""

import re
from dataclasses import dataclass
from typing import Callable

from .execution import JOB_BYTES, JOB_SECONDS, ExecutionError


BACKEND_ORDER = {
    "FILE_LIST": ("rg", "fd", "python"),
    "CONTENT_SEARCH": ("rg", "grep", "python"),
    "FUZZY_FILTER": ("fzf", "degraded"),
    "CLIPBOARD_WRITE": ("osc52", "wl-copy", "xclip", "xsel"),
    "CLIPBOARD_READ": ("wl-paste", "xclip"),
    "DIFF_STYLE": ("diff_renderer", "delta"),
    "PICKER": ("textual", "fzf"),
}
REFERENCES = {capability: backends[0] for capability, backends in BACKEND_ORDER.items()}
REFERENCES["CLIPBOARD_READ"] = None
DEFAULT_SETTINGS = {"registry_enabled": False, **{name.lower(): "auto" for name in BACKEND_ORDER}}
VERSION_PATTERNS = {
    "rg": r"ripgrep (\d+\.\d+\.\d+)(?: \(rev [0-9a-f]+\))?",
    "fd": r"fd (\d+\.\d+\.\d+)",
    "fzf": r"(\d+\.\d+\.\d+)(?: .*)?",
}


def validate_settings(settings, registered=None):
    """Return valid updates and errors without changing any settings."""
    if not isinstance(settings, dict):
        return {}, ["native_tools must be a mapping"]
    if registered is None:
        registered = {(capability, name) for capability, names in BACKEND_ORDER.items() for name in names}
    valid_updates, errors = {}, []
    for key, value in settings.items():
        if key == "registry_enabled":
            valid = type(value) is bool
        else:
            valid = isinstance(key, str) and key in DEFAULT_SETTINGS and isinstance(value, str) and (
                value == "auto" or (key.upper(), value) in registered
            )
        if valid:
            valid_updates[key] = value
        else:
            label = key if isinstance(key, str) and key in DEFAULT_SETTINGS else "unknown key"
            errors.append(f"Invalid native_tools setting: {label}")
    return valid_updates, errors


def parse_version(executable, output):
    """Parse the release version without caching or invoking a capability."""
    try:
        line = output.decode("utf-8").splitlines()[0]
    except (UnicodeError, IndexError):
        raise ExecutionError("parse_error") from None
    if executable in VERSION_PATTERNS:
        match = re.fullmatch(VERSION_PATTERNS[executable], line)
        if not match:
            raise ExecutionError("parse_error")
        return match.group(1)
    if not line.strip():
        raise ExecutionError("parse_error")
    return line.strip()


@dataclass(frozen=True)
class Job:
    argv: tuple[str, ...] = ()
    stdin_bytes: bytes | None = None


@dataclass(frozen=True)
class Descriptor:
    identity: str
    capability: str
    executable: str | None = None
    planes: frozenset[str] = frozenset({"host"})
    validate: Callable | None = None
    build: Callable | None = None
    parse: Callable | None = None
    adapter: Callable | None = None
    accepted_exits: frozenset[int] = frozenset({0})
    seconds: float = JOB_SECONDS
    stdout_limit: int = JOB_BYTES
    stderr_limit: int = JOB_BYTES
    interactive: bool = False

    def version(self, output):
        return parse_version(self.executable, output)


def default_descriptors():
    """Expose probes without enabling unapproved consumer payload contracts."""
    native = {"rg", "fd", "fzf", "grep", "wl-copy", "wl-paste", "xclip", "xsel", "delta"}
    return tuple(
        Descriptor(
            backend, capability, backend if backend in native else None,
            frozenset({"host", "environment"}) if capability in {"FILE_LIST", "CONTENT_SEARCH"} else frozenset({"host"}),
            interactive=capability == "PICKER",
        )
        for capability, backends in BACKEND_ORDER.items() for backend in backends
    )
