"""Verified host installation with locked, durable publication and recovery."""

import hashlib
import gzip
import json
import logging
import os
import shutil
import stat
import tarfile
import tempfile
import threading
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path, PurePosixPath

from .descriptors import parse_version
from .execution import ExecutionError, HostExecutor, PROBE_BYTES, PROBE_SECONDS
from .pins import host_platform, https_url, load_manifest, safe_member, validate_record


_log = logging.getLogger(__name__)
COMPRESSED_BYTES = 32 * 1024 * 1024
MEMBER_BYTES = 64 * 1024 * 1024
ARCHIVE_ENTRIES = 1024
TRANSFER_SECONDS = 60.0
LOCK_SECONDS = 10.0


class InstallError(Exception):
    """Expose a stable failure identity without captured output or URLs."""


def _check(deadline, cancel):
    if cancel.is_set():
        raise InstallError("cancelled")
    if time.monotonic() >= deadline:
        raise InstallError("timeout")


class _HTTPSRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, deadline, cancel):
        self.deadline = deadline
        self.cancel = cancel

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check(self.deadline, self.cancel)
        if not https_url(newurl):
            raise InstallError("unsafe_redirect")
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        redirected.timeout = max(0.001, self.deadline - time.monotonic())
        return redirected


class _HTTPSHandler(urllib.request.HTTPSHandler):
    def __init__(self, deadline, cancel):
        super().__init__()
        self.deadline = deadline
        self.cancel = cancel

    def https_open(self, request):
        _check(self.deadline, self.cancel)
        request.timeout = max(0.001, self.deadline - time.monotonic())
        return super().https_open(request)


def download(url, destination, deadline, cancel):
    """Stream HTTPS with a cumulative byte limit and monotonic deadline."""
    if not https_url(url):
        raise InstallError("unsafe_url")
    _check(deadline, cancel)
    opener = urllib.request.build_opener(_HTTPSRedirect(deadline, cancel), _HTTPSHandler(deadline, cancel))
    with opener.open(url, timeout=max(0.001, deadline - time.monotonic())) as response:
        declared = response.headers.get("Content-Length")
        if declared is not None and int(declared) > COMPRESSED_BYTES:
            raise InstallError("compressed_limit")
        total = 0
        with destination.open("xb") as output:
            while True:
                _check(deadline, cancel)
                if response.fp is None:
                    break
                response.fp.raw._sock.settimeout(max(0.001, deadline - time.monotonic()))
                # read1 returns after one socket read, including slow transfers.
                chunk = response.read1(min(65536, COMPRESSED_BYTES - total + 1))
                _check(deadline, cancel)
                if not chunk:
                    break
                total += len(chunk)
                if total > COMPRESSED_BYTES:
                    raise InstallError("compressed_limit")
                output.write(chunk)
        if declared is not None and total != int(declared):
            raise InstallError("incomplete_download")


def _regular(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise InstallError("unsafe_path")


def _directory(path):
    existed = path.exists()
    path.mkdir(mode=0o700, exist_ok=True)
    if not stat.S_ISDIR(path.lstat().st_mode):
        raise InstallError("unsafe_path")
    if not existed:
        _flush(path.parent)
    return path


def _tree(path):
    """Reject links before removing abandoned installer-owned staging."""
    for directory, dirs, files in os.walk(path, followlinks=False):
        for name in dirs:
            if not stat.S_ISDIR((Path(directory) / name).lstat().st_mode):
                raise InstallError("unsafe_path")
        for name in files:
            _regular(Path(directory) / name)


def _digest(path):
    _regular(path)
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def _flush(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _read_json(path):
    if not path.exists() and not path.is_symlink():
        return None
    _regular(path)
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path, value):
    if path.exists() or path.is_symlink():
        _regular(path)
    temp = path.with_suffix(".tmp")
    if temp.exists() or temp.is_symlink():
        _regular(temp)
        temp.unlink()
    with temp.open("x", encoding="utf-8") as output:
        json.dump(value, output, sort_keys=True)
        output.write("\n")
        output.flush()
        os.fsync(output.fileno())
    os.replace(temp, path)
    _flush(path.parent)


def _validate_identity(identity, tool):
    if not isinstance(identity, dict) or set(identity) != {"sha256", "artifact"}:
        raise InstallError("recovery_required")
    digest = identity["sha256"]
    if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        raise InstallError("recovery_required")
    validate_record(identity["artifact"])
    if identity["artifact"]["tool"] != tool:
        raise InstallError("recovery_required")


def _validate_receipt(receipt, tool):
    if not isinstance(receipt, dict) or set(receipt) != {"binary", "previous"}:
        raise InstallError("recovery_required")
    _validate_identity(receipt["binary"], tool)
    previous = receipt["previous"]
    if previous is not None and (not isinstance(previous, str) or len(previous) != 64
                                 or any(c not in "0123456789abcdef" for c in previous)):
        raise InstallError("recovery_required")


def _extract(archive, record, staged, deadline, cancel):
    if archive.stat().st_size > COMPRESSED_BYTES:
        raise InstallError("compressed_limit")
    if _digest(archive) != record["sha256"]:
        raise InstallError("checksum_mismatch")
    root = PurePosixPath(record["member"]).parent
    seen, total, selected = set(), 0, None
    class BoundedArchive:
        def __init__(self, stream):
            self.stream = stream
            self.total = 0

        def read(self, size):
            _check(deadline, cancel)
            data = self.stream.read(size)
            self.total += len(data)
            # Bound padding and extension headers too, before tarfile parses them.
            if self.total > MEMBER_BYTES + ARCHIVE_ENTRIES * 1024:
                raise InstallError("archive_limit")
            return data

    with gzip.open(archive, "rb") as expanded, tarfile.open(fileobj=BoundedArchive(expanded), mode="r|") as source:
        for member in source:
            _check(deadline, cancel)
            name = member.name
            path = PurePosixPath(name)
            if (len(seen) >= ARCHIVE_ENTRIES or not safe_member(name) or name in seen
                    or not (member.isfile() or member.isdir())
                    or (root != PurePosixPath(".") and path != root and root not in path.parents)):
                raise InstallError("unsafe_archive")
            seen.add(name)
            if member.isfile():
                total += member.size
                if total > MEMBER_BYTES:
                    raise InstallError("member_limit")
            if name == record["member"]:
                if not member.isfile():
                    raise InstallError("missing_executable")
                selected = bytearray()
                with source.extractfile(member) as binary:
                    while True:
                        _check(deadline, cancel)
                        chunk = binary.read(65536)
                        if not chunk:
                            break
                        selected.extend(chunk)
        _check(deadline, cancel)
    if selected is None:
        raise InstallError("missing_executable")
    # All members pass inspection before any executable bytes are written.
    staged.write_bytes(selected)
    staged.chmod(0o755)


class Installer:
    def __init__(self, root=None, manifest_path=None, transport=download, cancel=None):
        from hermes_constants import get_hermes_home

        self.manifest = load_manifest() if manifest_path is None else load_manifest(manifest_path)
        self.root = Path(root) if root is not None else get_hermes_home() / "bin"
        self.transport = transport
        self.cancel = cancel if cancel is not None else threading.Event()

    def requested(self, tool=None):
        if tool is not None and tool not in self.manifest["core"]:
            raise ValueError("unknown_tool")
        return [tool] if tool is not None else list(self.manifest["core"])

    @contextmanager
    def _locked(self, tool):
        import fcntl

        self.root.parent.mkdir(parents=True, exist_ok=True)
        _directory(self.root)
        control = _directory(_directory(self.root / ".native-tools") / tool)
        lock = control / "install.lock"
        fd = os.open(lock, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        try:
            _regular(lock)
            deadline = time.monotonic() + LOCK_SECONDS
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    # Contention is expected; the bounded wait preserves the owner.
                    if time.monotonic() >= deadline:
                        raise InstallError("lock_timeout") from None
                    _check(deadline, self.cancel)
                    self.cancel.wait(min(0.02, max(0, deadline - time.monotonic())))
            _tree(control)
            yield control
        finally:
            os.close(fd)

    def _reconcile(self, control, destination, tool):
        prepared = _read_json(control / "prepared.json")
        if prepared is None:
            return
        if not isinstance(prepared, dict) or set(prepared) != {"old", "new", "previous"}:
            raise InstallError("recovery_required")
        _validate_identity(prepared["new"], tool)
        if prepared["old"] is not None:
            _validate_identity(prepared["old"], tool)
        receipt = {"binary": prepared["new"], "previous": prepared["previous"]}
        _validate_receipt(receipt, tool)
        actual = _digest(destination) if destination.exists() or destination.is_symlink() else None
        if actual == prepared["new"]["sha256"]:
            _flush(destination.parent)
            _write_json(control / "committed.json", receipt)
        elif prepared["old"] is not None and actual == prepared["old"]["sha256"]:
            committed = _read_json(control / "committed.json")
            _validate_receipt(committed, tool)
            if committed["binary"] != prepared["old"]:
                raise InstallError("recovery_required")
        elif not (prepared["old"] is None and actual is None):
            raise InstallError("recovery_required")
        (control / "prepared.json").unlink()
        _flush(control)

    def _current(self, control, destination, tool):
        committed = _read_json(control / "committed.json")
        if destination.exists() or destination.is_symlink():
            _regular(destination)
            if committed is None:
                raise InstallError("unmanaged_destination")
            _validate_receipt(committed, tool)
            if _digest(destination) != committed["binary"]["sha256"]:
                raise InstallError("unmanaged_destination")
        elif committed is not None:
            raise InstallError("recovery_required")
        return committed

    def _probe(self, staged, record):
        output = HostExecutor().run(
            [str(staged.absolute()), "--version"], str(staged.parent.absolute()), None,
            time.monotonic() + PROBE_SECONDS, PROBE_BYTES, PROBE_BYTES, self.cancel,
        )
        if not output.cleaned_up or output.exit_code != 0:
            raise InstallError("probe_failed")
        if parse_version(record["executable"], output.stdout or output.stderr) != record["version"]:
            raise InstallError("version_mismatch")

    def _previous(self, control, destination, current, staging):
        if current is None:
            return None
        identity = current["binary"]
        previous = _directory(control / "previous")
        generation = previous / identity["sha256"]
        if generation.exists() or generation.is_symlink():
            if not stat.S_ISDIR(generation.lstat().st_mode):
                raise InstallError("unsafe_path")
            saved = _read_json(generation / "receipt.json")
            _validate_receipt(saved, identity["artifact"]["tool"])
            if saved["binary"] != identity or _digest(generation / "executable") != identity["sha256"]:
                raise InstallError("recovery_required")
        else:
            recovery = _directory(staging / "recovery")
            shutil.copyfile(destination, recovery / "executable")
            (recovery / "executable").chmod(0o755)
            if _digest(recovery / "executable") != identity["sha256"]:
                raise InstallError("recovery_required")
            shutil.copyfile(Path(__file__).with_name("licenses") / (identity["artifact"]["tool"] + ".txt"),
                            recovery / "LICENSE")
            _flush(recovery / "executable")
            _flush(recovery / "LICENSE")
            _write_json(recovery / "receipt.json", current)
            os.rename(recovery, generation)
            _flush(previous)
        return identity["sha256"]

    def _publish(self, control, destination, current, staged, record, staging):
        identity = {"sha256": _digest(staged), "artifact": record}
        previous = self._previous(control, destination, current, staging)
        _flush(staged)
        _check(float("inf"), self.cancel)
        prepared = {"old": current["binary"] if current else None,
                    "new": identity, "previous": previous}
        _write_json(control / "prepared.json", prepared)
        os.replace(staged, destination)
        _flush(destination.parent)
        _write_json(control / "committed.json", {"binary": identity, "previous": previous})
        (control / "prepared.json").unlink()
        _flush(control)

    def _transaction(self, tool, record, recovery=None):
        with self._locked(tool) as control:
            destination = self.root / tool
            self._reconcile(control, destination, tool)
            current = self._current(control, destination, tool)
            staging_root = _directory(control / "staging")
            for abandoned in staging_root.iterdir():
                if abandoned.is_dir():
                    shutil.rmtree(abandoned)
                else:
                    abandoned.unlink()
            staging = Path(tempfile.mkdtemp(dir=staging_root))
            try:
                staged = staging / "executable"
                if recovery is None:
                    deadline = time.monotonic() + TRANSFER_SECONDS
                    archive = staging / "release.tar.gz"
                    self.transport(record["url"], archive, deadline, self.cancel)
                    _check(deadline, self.cancel)
                    _extract(archive, record, staged, deadline, self.cancel)
                else:
                    generation = control / "previous" / recovery
                    saved = _read_json(generation / "receipt.json")
                    _validate_receipt(saved, tool)
                    if _digest(generation / "executable") != recovery or saved["binary"]["sha256"] != recovery:
                        raise InstallError("recovery_required")
                    record = saved["binary"]["artifact"]
                    shutil.copyfile(generation / "executable", staged)
                    staged.chmod(0o755)
                self._probe(staged, record)
                license_file = control / "LICENSE"
                if license_file.exists() or license_file.is_symlink():
                    _regular(license_file)
                shutil.copyfile(Path(__file__).with_name("licenses") / (tool + ".txt"), license_file)
                _flush(license_file)
                self._publish(control, destination, current, staged, record, staging)
            finally:
                shutil.rmtree(staging)

    def install(self, tool):
        self.requested(tool)
        pair = host_platform()
        record = next((r for r in self.manifest["records"]
                       if r["tool"] == tool and (r["os"], r["architecture"]) == pair), None)
        if record is None:
            return {"tool": tool, "ok": False, "reason": "unsupported_platform"}
        try:
            self._transaction(tool, record)
        except Exception as error:
            # Log only stable codes; transport exceptions can contain credentials.
            reason = (str(error) if isinstance(error, InstallError) else error.outcome
                      if isinstance(error, ExecutionError) else "transaction_failed")
            try:
                raise InstallError(reason) from None
            except InstallError:
                _log.error("Native install failed: %s", tool, exc_info=True)
            return {"tool": tool, "ok": False, "reason": reason}
        return {"tool": tool, "ok": True, "reason": None}

    def recover(self, tool, generation):
        """Restore a retained generation through the same publication protocol."""
        self.requested(tool)
        if (not isinstance(generation, str) or len(generation) != 64
                or any(c not in "0123456789abcdef" for c in generation)):
            raise InstallError("recovery_required")
        if host_platform() != ("linux", "x86_64"):
            raise InstallError("unsupported_platform")
        self._transaction(tool, None, recovery=generation)
