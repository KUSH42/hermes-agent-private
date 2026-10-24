"""Installation acceptance protects executable bytes and recoverable state."""

import copy
import hashlib
import http.server
import io
import json
import os
import subprocess
import sys
import tarfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

import pytest

from hermes_cli.native_tools import Context, Registry
from hermes_cli.native_tools import install, pins


def artifact(tool="rg", version="1.2.3", body=None, members=None):
    label = {"rg": "ripgrep ", "fd": "fd ", "fzf": ""}[tool]
    binary = (f"#!{sys.executable}\nimport sys\nprint({label + version!r})\n".encode()
              if body is None else body)
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w:gz") as archive:
        for name, data, kind in members or [("release/" + tool, binary, tarfile.REGTYPE)]:
            member = tarfile.TarInfo(name)
            member.type = kind
            member.size = len(data) if kind == tarfile.REGTYPE else 0
            member.mode = 0o755
            archive.addfile(member, io.BytesIO(data))
    return stream.getvalue(), binary


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(pins.platform, "system", lambda: "Linux")
    monkeypatch.setattr(pins.platform, "machine", lambda: "x86_64")
    manifest = pins.load_manifest()
    payloads, binaries = {}, {}
    for record in manifest["records"]:
        tool = record["tool"]
        data, binary = artifact(tool)
        record.update(version="1.2.3", sha256=hashlib.sha256(data).hexdigest(), member="release/" + tool,
                      url=f"https://github.com/{record['repository']}/releases/download/1.2.3/{tool}.tar.gz",
                      license_url=f"https://github.com/{record['repository']}/blob/1.2.3/LICENSE")
        payloads[record["url"]] = data
        binaries[tool] = binary
    manifest_path = tmp_path / "pins.json"
    manifest_path.write_text(json.dumps(manifest))

    def transport(url, destination, deadline, cancel):
        destination.write_bytes(payloads[url])

    def factory():
        return install.Installer(manifest_path=manifest_path, transport=transport)

    return factory, manifest, manifest_path, payloads, binaries


def cli(setup, tool=None, *, before="", extra=(), truncated=False):
    """Use the real main parser with a local HTTP server transport only in tests."""
    factory, manifest, manifest_path, payloads, binaries = setup

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            name = self.path.rsplit("/", 1)[-1]
            record = next(r for r in manifest["records"] if r["tool"] == name)
            data = payloads[record["url"]]
            self.send_response(200)
            self.send_header("Content-Length", str(len(data) + int(truncated)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            # Synthetic request data does not belong in test output.
            return

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    script = '''
import functools, sys, urllib.request
from hermes_cli.native_tools import install
server_url = sys.argv[2]

def transport(url, destination, deadline, cancel):
    name = url.rsplit('/', 1)[-1].split('.')[0]
    with urllib.request.urlopen(server_url + '/' + name, timeout=3) as response:
        destination.write_bytes(response.read())

install.Installer = functools.partial(install.Installer, manifest_path=sys.argv[1], transport=transport)
BEFORE
sys.argv = ['hermes', 'native', 'install'] + sys.argv[3:]
from hermes_cli.main import main
main()
'''.replace("BEFORE", before)
    try:
        return subprocess.run([sys.executable, "-c", script, str(manifest_path),
                               f"http://127.0.0.1:{server.server_port}",
                               *([tool] if tool else []), *extra],
                              capture_output=True, text=True, timeout=20)
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def control(installer, tool="rg"):
    return installer.root / ".native-tools" / tool


def clean(installer, tool="rg"):
    staging = control(installer, tool) / "staging"
    assert not staging.exists() or not list(staging.iterdir())


def test_valid_install_publishes_only_verified_bytes(setup, monkeypatch):
    result = cli(setup, "rg")
    assert result.returncode == 0, result.stderr
    installer = setup[0]()
    assert (installer.root / "rg").read_bytes() == setup[4]["rg"]
    assert (installer.root / "rg").stat().st_mode & 0o7777 == 0o755
    assert (control(installer) / "LICENSE").read_bytes()
    monkeypatch.setattr(pins, "MANIFEST", setup[2])
    lookup = lambda name: [sys.executable, "-c", "print(" + repr(json.dumps([str(installer.root / name), "1.2.3"])) + ")"]
    row = Registry(managed_lookup=lookup).status(Context.host())[0]
    assert row["pin_state"] == "pinned" and row["version"] == "1.2.3"
    mismatch = Registry(managed_lookup=lambda name: [sys.executable, "-c", "print(" + repr(json.dumps([str(installer.root / "rg"), "0.9.0"])) + ")"]).status(Context.host())[0]
    assert mismatch["available"] and mismatch["pin_state"] == "unpinned"
    assert installer.install("rg")["ok"]
    assert installer.install("rg")["ok"]  # Reuse the verified recovery generation.
    clean(installer)


def test_corrupt_download_preserves_installed_binary(setup):
    installer = setup[0]()
    assert installer.install("rg")["ok"]
    before = (installer.root / "rg").read_bytes()
    setup[3][setup[1]["records"][0]["url"]] = b"corrupt"
    result = cli(setup, "rg")
    assert result.returncode == 1 and 'checksum_mismatch' in result.stdout
    assert (installer.root / "rg").read_bytes() == before
    clean(installer)


@pytest.mark.parametrize("first", [True, False])
def test_interrupted_install_never_exposes_partial_executable(setup, first):
    installer = setup[0]()
    if not first:
        assert installer.install("rg")["ok"]
    destination = installer.root / "rg"
    old = destination.read_bytes() if destination.exists() else None

    class Crash(BaseException):
        pass

    old_manifest = setup[2].parent / "old-pins.json"
    old_manifest.write_text(json.dumps(setup[1]))
    old_data = setup[3][setup[1]["records"][0]["url"]]
    data, new = artifact(body=setup[4]["rg"] + b"# new build\n")
    setup[1]["records"][0]["sha256"] = hashlib.sha256(data).hexdigest()
    setup[2].write_text(json.dumps(setup[1]))
    setup[3][setup[1]["records"][0]["url"]] = data
    installer = setup[0]()

    # Every flush, rename, replacement, and receipt deletion is a crash boundary.
    boundaries = []
    originals = {"fsync": os.fsync, "replace": os.replace, "rename": os.rename,
                 "unlink": Path.unlink}

    def trace(name):
        def wrapper(*args, **kwargs):
            boundaries.append(name)
            return originals[name](*args, **kwargs)
        return wrapper

    with patch.object(os, "fsync", trace("fsync")), patch.object(os, "replace", trace("replace")), \
            patch.object(os, "rename", trace("rename")), patch.object(Path, "unlink", trace("unlink")):
        assert installer.install("rg")["ok"]
    # Fault both sides of each boundary using a separate root per case.
    for index in range(len(boundaries)):
        for after in (False, True):
            case = setup[2].parent / f"crash-{first}-{index}-{after}"
            worker = install.Installer(root=case / "bin", manifest_path=setup[2], transport=installer.transport)
            if old is not None:
                initial = install.Installer(root=worker.root, manifest_path=old_manifest,
                    transport=lambda url, destination, deadline, cancel: destination.write_bytes(old_data))
                assert initial.install("rg")["ok"]
            count = 0

            def fault(name):
                def wrapper(*args, **kwargs):
                    nonlocal count
                    current = count
                    count += 1
                    if current == index and not after:
                        raise Crash()
                    result = originals[name](*args, **kwargs)
                    if current == index and after:
                        raise Crash()
                    return result
                return wrapper

            with patch.object(os, "fsync", fault("fsync")), patch.object(os, "replace", fault("replace")), \
                    patch.object(os, "rename", fault("rename")), patch.object(Path, "unlink", fault("unlink")):
                with pytest.raises(Crash):
                    worker.install("rg")
            path = worker.root / "rg"
            assert not path.exists() or path.read_bytes() in (old, new)
            assert worker.install("rg")["ok"], (index, after)
            clean(worker)


@pytest.mark.parametrize("system,machine", [("Linux", "arm64"), ("Linux", "other"),
    ("Darwin", "x86_64"), ("Windows", "amd64"), ("FreeBSD", "x86_64"),
    ("Android", "aarch64"), ("unknown", "unknown")])
def test_unsupported_platform_preserves_existing_fallback(setup, monkeypatch, system, machine):
    installer = setup[0]()
    monkeypatch.setattr(pins.platform, "system", lambda: system)
    monkeypatch.setattr(pins.platform, "machine", lambda: machine)
    assert installer.install("rg")["reason"] == "unsupported_platform"
    assert not installer.root.exists()
    assert pins.managed_lookup("rg") is None
    result = cli(setup, "rg", before=(
        "from hermes_cli.native_tools import pins; "
        f"pins.platform.system = lambda: {system!r}; pins.platform.machine = lambda: {machine!r}"))
    assert result.returncode == 1 and "unsupported_platform" in result.stdout
    assert not installer.root.exists()


@pytest.mark.parametrize("field,value", [("version", "latest"), ("version", "1.2"),
    ("sha256", "A" * 64), ("sha256", "a" * 63), ("url", "http://example.test"),
    ("url", "https://github.com/latest"), ("executable", "../rg"), ("format", "zip"),
    ("member", "/rg"), ("member", "release/../rg"), ("runtime_dependencies", ["python"]),
    ("license_url", "http://example.test"), ("os", "darwin"), ("architecture", "arm64"),
    ("repository", "../repo"), ("tool", "unknown"), ("extra", True)])
def test_invalid_manifest_cannot_start_download(setup, field, value):
    data = copy.deepcopy(setup[1])
    data["records"][0][field] = value
    setup[2].write_text(json.dumps(data))
    with pytest.raises(pins.ManifestError):
        setup[0]()
    assert not (setup[2].parent / "home" / "bin").exists()
    assert cli(setup, "rg").returncode == 2


@pytest.mark.parametrize("kind", ["missing", "duplicate", "unknown_core", "extra", "schema"])
def test_manifest_structure_rejects_ambiguous_install_ownership(setup, kind):
    data = copy.deepcopy(setup[1])
    if kind == "missing":
        data["records"][0].pop("sha256")
    elif kind == "duplicate":
        data["records"].append(data["records"][0])
    elif kind == "unknown_core":
        data["core"].append("unknown")
    elif kind == "extra":
        data["extra"] = True
    else:
        data["schema_version"] = True
    setup[2].write_text(json.dumps(data))
    assert cli(setup, "rg").returncode == 2


@pytest.mark.parametrize("name,kind", [("../escape", tarfile.REGTYPE), ("/escape", tarfile.REGTYPE),
    ("other/rg", tarfile.REGTYPE), ("release/link", tarfile.SYMTYPE),
    ("release/link", tarfile.LNKTYPE), ("release/device", tarfile.CHRTYPE),
    ("release/pipe", tarfile.FIFOTYPE), ("release/rg", tarfile.REGTYPE)])
def test_archive_escape_cannot_write_outside_staging(setup, name, kind):
    data, _ = artifact(members=[("release/rg", setup[4]["rg"], tarfile.REGTYPE), (name, b"data", kind)])
    record = setup[1]["records"][0]
    record["sha256"] = hashlib.sha256(data).hexdigest()
    setup[2].write_text(json.dumps(setup[1]))
    setup[3][record["url"]] = data
    result = cli(setup, "rg")
    assert result.returncode == 1 and "unsafe_archive" in result.stdout
    installer = setup[0]()
    assert not (installer.root / "rg").exists()
    assert not (setup[2].parent / "escape").exists()
    clean(installer)


def test_install_changes_no_environment_plane(setup):
    environment = dict(os.environ)
    path_binary = setup[2].parent / "path" / "rg"
    path_binary.parent.mkdir()
    path_binary.write_bytes(b"existing PATH bytes")
    result = cli(setup, "rg")
    assert result.returncode == 0
    assert dict(os.environ) == environment
    assert path_binary.read_bytes() == b"existing PATH bytes"
    assert cli(setup, "unknown").returncode == 2
    assert cli(setup, "rg", extra=("extra",)).returncode == 2


def test_runtime_dependency_cannot_enter_single_binary_manifest(setup):
    setup[1]["records"][0]["runtime_dependencies"] = ["runtime"]
    setup[2].write_text(json.dumps(setup[1]))
    with pytest.raises(pins.ManifestError):
        setup[0]()
    assert not (setup[2].parent / "home" / "bin").exists()


@pytest.mark.parametrize("failure", ["mismatch", "hang", "exit", "output", "transfer", "compressed", "members", "entries", "timeout", "cancel"])
def test_probe_failure_or_resource_limit_preserves_previous_binary(setup, monkeypatch, failure):
    installer = setup[0]()
    assert installer.install("rg")["ok"]
    before = (installer.root / "rg").read_bytes()
    record = setup[1]["records"][0]
    body = {"mismatch": f"#!{sys.executable}\nprint('ripgrep 9.9.9')\n".encode(),
            "hang": f"#!{sys.executable}\nimport time\ntime.sleep(30)\n".encode(),
            "exit": f"#!{sys.executable}\nraise SystemExit(1)\n".encode(),
            "output": f"#!{sys.executable}\nprint('x'*100000)\n".encode()}.get(failure)
    if body:
        data, _ = artifact(body=body)
        record["sha256"] = hashlib.sha256(data).hexdigest()
        setup[3][record["url"]] = data
        setup[2].write_text(json.dumps(setup[1]))
        installer = setup[0]()
    if failure in {"compressed", "members", "entries"}:
        monkeypatch.setattr(install, {"compressed": "COMPRESSED_BYTES", "members": "MEMBER_BYTES", "entries": "ARCHIVE_ENTRIES"}[failure], 0 if failure == "entries" else 1)
    if failure == "transfer":
        def broken(url, destination, deadline, cancel):
            destination.write_bytes(b"partial")
            raise OSError("synthetic transfer failure")
        installer.transport = broken
    if failure == "timeout":
        monkeypatch.setattr(install, "TRANSFER_SECONDS", 0)
    if failure == "cancel":
        installer.cancel.set()
    assert not installer.install("rg")["ok"]
    assert (installer.root / "rg").read_bytes() == before
    clean(installer)


def test_batch_keeps_successes_and_reports_each_failure(setup):
    setup[3][setup[1]["records"][1]["url"]] = b"corrupt"
    result = cli(setup)
    assert result.returncode == 1, result.stderr
    rows = [json.loads(line) for line in result.stdout.splitlines() if line.startswith('{')]
    assert [r["tool"] for r in rows[:-1]] == setup[1]["core"]
    assert [r["ok"] for r in rows[:-1]] == [True, False, True]
    assert rows[-1] == {"attempted": 3, "ok": False}


def test_process_lock_preserves_publication_and_recovery_state(setup):
    installer = setup[0]()
    assert installer.install("rg")["ok"]
    archive = setup[2].parent / "release.tar.gz"
    archive.write_bytes(setup[3][setup[1]["records"][0]["url"]])
    marker = setup[2].parent / "locked"
    script = """
import functools, sys, time
from pathlib import Path
from hermes_cli.native_tools import install
archive, marker, mode = Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4]
def transport(url, destination, deadline, cancel):
    if mode == 'hold':
        marker.touch()
        time.sleep(30)
    destination.write_bytes(archive.read_bytes())
if mode == 'timeout':
    install.LOCK_SECONDS = 0.1
install.Installer = functools.partial(install.Installer, manifest_path=sys.argv[1], transport=transport)
sys.argv = ['hermes', 'native', 'install', 'rg']
from hermes_cli.main import main
main()
"""
    args = [sys.executable, "-c", script, str(setup[2]), str(archive), str(marker)]
    holder = subprocess.Popen([*args, "hold"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    waiting = None
    try:
        deadline = time.monotonic() + 5
        while not marker.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert marker.exists()
        timeout = subprocess.run([*args, "timeout"], capture_output=True, timeout=5)
        assert timeout.returncode == 1 and b"lock_timeout" in timeout.stdout
        waiting = subprocess.Popen([*args, "wait"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        time.sleep(0.1)
        assert waiting.poll() is None
        holder.kill()
        holder.wait(timeout=3)
        out, err = waiting.communicate(timeout=10)
        assert waiting.returncode == 0, err
        assert b'"ok": true' in out
        clean(installer)
    finally:
        for process in (holder, waiting):
            if process is not None:
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=3)
                process.stdout.close()
                process.stderr.close()


def test_recovery_receipt_restores_a_usable_previous_binary(setup):
    installer = setup[0]()
    assert installer.install("rg")["ok"]
    old = (installer.root / "rg").read_bytes()
    generation = hashlib.sha256(old).hexdigest()
    # A changed build of the same parsed version gives distinct verified bytes.
    data, new = artifact(body=old + b"# changed build\n")
    setup[1]["records"][0]["sha256"] = hashlib.sha256(data).hexdigest()
    setup[3][setup[1]["records"][0]["url"]] = data
    setup[2].write_text(json.dumps(setup[1]))
    installer = setup[0]()
    assert installer.install("rg")["ok"]
    assert (installer.root / "rg").read_bytes() == new
    installer.recover("rg", generation)
    assert (installer.root / "rg").read_bytes() == old
    result = subprocess.run([str(installer.root / "rg"), "--files"], capture_output=True, timeout=2)
    assert result.returncode == 0
    assert Registry(managed_lookup=lambda name: [sys.executable, "-c", "print(" + repr(json.dumps([str(installer.root / name), "1.2.3"])) + ")"]).status(Context.host())[0]["pin_state"] == "pinned"
    assert (control(installer) / "previous" / generation / "executable").read_bytes() == old


@pytest.mark.parametrize("target", ["root", "private", "tool", "lock", "binary", "staging", "previous", "prepared", "committed"])
def test_symlink_cannot_redirect_installer_writes(setup, target):
    installer = setup[0]()
    outside = setup[2].parent / "outside"
    outside.mkdir()
    paths = {"root": installer.root, "private": installer.root / ".native-tools",
             "tool": control(installer), "lock": control(installer) / "install.lock",
             "binary": installer.root / "rg", "staging": control(installer) / "staging",
             "previous": control(installer) / "previous", "prepared": control(installer) / "prepared.json",
             "committed": control(installer) / "committed.json"}
    path = paths[target]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.symlink_to(outside, target_is_directory=True)
    assert not installer.install("rg")["ok"]
    assert not list(outside.iterdir())


def test_sigint_cleans_active_staging_and_stops_batch(setup):
    result = cli(setup, before="install.Installer.func._probe = lambda *args: __import__('os').kill(__import__('os').getpid(), 2)")
    assert result.returncode == 130, result.stderr
    installer = setup[0]()
    assert not (installer.root / "rg").exists()
    assert not control(installer, "fd").exists()
    clean(installer)


@pytest.mark.parametrize("failure", ["mismatch", "hang", "exit", "output", "compressed", "members", "entries", "timeout", "transfer"])
def test_cli_failure_preserves_fallback_and_cleans_staging(setup, failure):
    installer = setup[0]()
    assert installer.install("rg")["ok"]
    before_bytes = (installer.root / "rg").read_bytes()
    if failure in {"mismatch", "hang", "exit", "output"}:
        body = {"mismatch": "print('ripgrep 9.9.9')", "hang": "import time; time.sleep(30)",
                "exit": "raise SystemExit(1)", "output": "print('x'*100000)"}[failure]
        data, _ = artifact(body=(f"#!{sys.executable}\n" + body + "\n").encode())
        setup[1]["records"][0]["sha256"] = hashlib.sha256(data).hexdigest()
        setup[2].write_text(json.dumps(setup[1]))
        setup[3][setup[1]["records"][0]["url"]] = data
    before = {"compressed": "install.COMPRESSED_BYTES = 1", "members": "install.MEMBER_BYTES = 1",
              "entries": "install.ARCHIVE_ENTRIES = 0", "timeout": "install.TRANSFER_SECONDS = 0"}.get(failure, "")
    result = cli(setup, "rg", before=before, truncated=failure == "transfer")
    assert result.returncode == 1, result.stderr
    assert (installer.root / "rg").read_bytes() == before_bytes
    clean(installer)


def test_unmanaged_destination_and_unknown_receipts_preserve_user_bytes(setup):
    installer = setup[0]()
    installer.root.mkdir(parents=True)
    destination = installer.root / "rg"
    destination.write_bytes(b"user bytes")
    assert installer.install("rg")["reason"] == "unmanaged_destination"
    assert destination.read_bytes() == b"user bytes"
    destination.unlink()
    assert installer.install("rg")["ok"]
    committed = json.loads((control(installer) / "committed.json").read_text())
    preparation = {"old": committed["binary"], "new": committed["binary"], "previous": None}
    (control(installer) / "prepared.json").write_text(json.dumps(preparation))
    destination.write_bytes(b"foreign bytes")
    assert installer.install("rg")["reason"] == "recovery_required"
    assert destination.read_bytes() == b"foreign bytes"
    assert (control(installer) / "prepared.json").exists()


def test_https_stream_closure_preserves_complete_download_and_enforces_redirects(tmp_path, monkeypatch):
    from types import SimpleNamespace

    class Response:
        headers = {"Content-Length": "7"}
        fp = SimpleNamespace(raw=SimpleNamespace(_sock=SimpleNamespace(settimeout=lambda value: None)))

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read1(self, size):
            self.fp = None  # HTTPResponse closes fp after the declared final byte.
            return b"archive"

    monkeypatch.setattr(install.urllib.request, "build_opener",
                        lambda *handlers: SimpleNamespace(open=lambda *args, **kwargs: Response()))
    destination = tmp_path / "archive"
    install.download("https://example.test/asset", destination, time.monotonic() + 1, threading.Event())
    assert destination.read_bytes() == b"archive"
    with pytest.raises(install.InstallError, match="unsafe_url"):
        install.download("http://example.test/asset", tmp_path / "other", time.monotonic() + 1, threading.Event())
    redirect = install._HTTPSRedirect(time.monotonic() + 1, threading.Event())
    with pytest.raises(install.InstallError, match="unsafe_redirect"):
        redirect.redirect_request(None, None, 302, "redirect", {}, "http://example.test/asset")


@pytest.mark.parametrize("output,valid", [(b"ripgrep 1.2.3 (rev abc012)\nfeatures", True),
    (b"ripgrep 1.2.3\nfeatures", True), (b"ripgrep 1.2.3 unexpected", False),
    (b"ripgrep 1.2.3 (rev NOTHEX)", False)])
def test_upstream_revision_suffix_keeps_exact_release_version(output, valid):
    from hermes_cli.native_tools.descriptors import parse_version
    from hermes_cli.native_tools.execution import ExecutionError

    if valid:
        assert parse_version("rg", output) == "1.2.3"
    else:
        with pytest.raises(ExecutionError, match="parse_error"):
            parse_version("rg", output)


def test_unclaimed_executor_preserves_installed_bytes(setup, monkeypatch):
    """An unsupported containment mechanism must not replace a verified install."""
    from hermes_cli.native_tools import HostExecutor

    installer = setup[0]()
    assert installer.install("rg")["ok"]
    before = (installer.root / "rg").read_bytes()
    monkeypatch.setattr(HostExecutor, "bounded_cleanup", property(lambda self: False))
    # The per-spawn check, rather than the advisory property, owns admission.
    from hermes_cli.native_tools import execution

    monkeypatch.setattr(execution._Containment, "delegated_root", staticmethod(lambda: None))
    assert installer.install("rg")["reason"] == "unsupported_executor"
    assert (installer.root / "rg").read_bytes() == before
    clean(installer)
