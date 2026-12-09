"""The newest Ollama release: find it, download the official installer, install it.

Agentus runs its own copy of the installed Ollama (``ollama_own``). The installed Ollama
updates itself only while the Ollama tray app runs, and with Agentus' copy in use the tray
app usually does not (2026-12-09: not running), so nothing kept Ollama current. Agentus
now asks GitHub for the newest release (version, size and SHA256 of OllamaSetup.exe) at
start and every hour, and on request:

1. downloads the installer (2 GB for 0.40.21), continued after an interruption,
2. checks its SHA256 against the one GitHub publishes,
3. runs it silently with the switches Ollama's own updater uses
   (app/updater/updater_windows.go). It installs for the current user
   (``PrivilegesRequired=lowest`` in ollama.iss): no admin rights,
4. takes the new version over into its copy (``OwnOllama.apply_update``), which
   switches at the next start of Agentus.

The installer ends every ``ollama.exe`` and ``llama-server.exe`` by name before it copies
(``TaskKill`` in ollama.iss), Agentus' copy included. Agentus stops its copy first and
starts it again afterwards, so that is no crash. The installer starts the Ollama tray app
when it is done; when the tray app did not run before, Agentus closes it again.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from app.common.http import client
from app.http.app import ApiModel
from app.runtime.ollama_source import clean_version, find_source, is_newer

log = logging.getLogger("agentus.runtime.ollama")

GITHUB_LATEST = "https://api.github.com/repos/ollama/ollama/releases/latest"
UPDATE_URL = "https://ollama.com/api/update"
SETUP_NAME = "OllamaSetup.exe"
CHECK_SEC = 3600.0
FIRST_CHECK_DELAY_SEC = 20.0
INSTALL_TIMEOUT_SEC = 20 * 60
TRAY_EXE = "ollama app.exe"
TRAY_WAIT_SEC = 15.0
# The installed Ollama takes 3.4 GB (0.40.21); the installer replaces it in place.
INSTALL_RESERVE = 4 * 1024**3
SPARE_BYTES = 1024**3
LOG_NAME = "ollama-update.log"
_CHUNK = 4 * 1024 * 1024
_CREATE_NO_WINDOW = 0x08000000
# Ollama's updater passes these; /VERYSILENT and /SUPPRESSMSGBOXES when no one watches.
INSTALL_ARGS = (
    "/CLOSEAPPLICATIONS",
    "/FORCECLOSEAPPLICATIONS",
    "/SP-",
    "/NOCANCEL",
    "/SILENT",
    "/VERYSILENT",
    "/SUPPRESSMSGBOXES",
    "/NORESTART",
)
_URL_VERSION = re.compile(r"/v(\d+\.\d+\.\d+[^/]*)/")

Phase = Literal["download", "verify", "install", "adopt", "done", "failed", "cancelled"]
_RUNNING: tuple[str, ...] = ("download", "verify", "install", "adopt")


class UpgradeError(Exception):
    def __init__(self, key: str, detail: str = "") -> None:
        super().__init__(key)
        self.key = key
        self.detail = detail


class UpgradeCancelled(Exception):
    pass


@dataclass(frozen=True)
class Release:
    version: str
    url: str | None = None
    size: int | None = None
    sha256: str | None = None


class UpgradeStatus(ApiModel):
    phase: Phase
    version: str
    completed: int | None = None
    total: int | None = None
    error_key: str | None = None
    detail: str | None = None
    log_path: str | None = None
    # The new version waits in Agentus' copy for the next start.
    staged: bool = False


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def fetch_latest(installed: str | None) -> Release | None:
    """The newest Ollama release for Windows. GitHub tells size and SHA256; when it cannot
    be reached, Ollama's own update service tells version and URL (enough to report it)."""
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "Agentus-Network"}
    try:
        with client(timeout_sec=15.0) as http:
            response = http.get(GITHUB_LATEST, headers=headers)
        if response.status_code == 200:
            data = response.json()
            version = clean_version(data.get("tag_name")) if isinstance(data, dict) else None
            if version and not data.get("draft") and not data.get("prerelease"):
                for asset in data.get("assets") or []:
                    if isinstance(asset, dict) and asset.get("name") == SETUP_NAME:
                        digest = str(asset.get("digest") or "")
                        sha = digest[len("sha256:") :].lower() if digest.startswith("sha256:") else None
                        size = asset.get("size")
                        return Release(
                            version=version,
                            url=str(asset.get("browser_download_url") or "") or None,
                            size=int(size) if isinstance(size, int) and size > 0 else None,
                            sha256=sha if sha and re.fullmatch(r"[0-9a-f]{64}", sha) else None,
                        )
                return Release(version=version)
        log.info("GitHub answered %s for the newest Ollama release", response.status_code)
    except Exception:
        log.info("GitHub not reachable for the newest Ollama release", exc_info=True)
    params = {"os": "windows", "arch": "amd64", "version": installed or "0.0.0"}
    try:
        with client(timeout_sec=15.0) as http:
            response = http.get(UPDATE_URL, params=params, headers={"User-Agent": "Agentus-Network"})
        if response.status_code == 204 and installed:
            return Release(version=installed)
        if response.status_code == 200:
            url = str((response.json() or {}).get("url") or "")
            found = _URL_VERSION.search(url)
            version = clean_version(found.group(1)) if found else None
            if version:
                return Release(version=version, url=url or None)
    except Exception:
        log.info("Ollama's update service not reachable", exc_info=True)
    return None


def download(
    url: str,
    dest: Path,
    *,
    expected: int | None,
    should_stop: Callable[[], bool],
    on_progress: Callable[[int, int], None],
) -> None:
    """Download ``url`` to ``dest``; a part already there is continued (Range)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    have = dest.stat().st_size if dest.exists() else 0
    if expected and have == expected:
        on_progress(have, expected)
        return
    if expected and have > expected:
        dest.unlink()
        have = 0
    headers = {"User-Agent": "Agentus-Network"}
    if have:
        headers["Range"] = f"bytes={have}-"
    try:
        with client(timeout_sec=60.0) as http:
            # GitHub answers with a redirect to its file storage.
            with http.stream("GET", url, headers=headers, follow_redirects=True) as response:
                if response.status_code not in {200, 206}:
                    raise UpgradeError("runtime.own.upgradeDownload", f"HTTP {response.status_code}")
                if response.status_code == 200:
                    have = 0  # the whole file again
                total = expected or 0
                with open(dest, "ab" if have else "wb") as out:
                    for chunk in response.iter_bytes(_CHUNK):
                        if should_stop():
                            raise UpgradeCancelled
                        out.write(chunk)
                        have += len(chunk)
                        on_progress(have, total)
    except (UpgradeError, UpgradeCancelled):
        raise
    except Exception as exc:
        raise UpgradeError("runtime.own.upgradeDownload", str(exc)[:300]) from exc
    if expected and dest.stat().st_size != expected:
        raise UpgradeError("runtime.own.upgradeDownload", f"size {dest.stat().st_size} != {expected}")


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(_CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


def run_installer(exe: Path, log_path: Path) -> int:
    """Run the Ollama installer silently; its exit code. The log lands in ``log_path``."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    # Ollama's updater sets the folder and names the log relatively: "only relative seems reliable".
    result = subprocess.run(
        [str(exe), *INSTALL_ARGS, f"/LOG={log_path.name}"],
        cwd=str(log_path.parent),
        creationflags=_CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        timeout=INSTALL_TIMEOUT_SEC,
        check=False,
    )
    return int(result.returncode)


def tray_running() -> bool:
    try:
        raw = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {TRAY_EXE}", "/FO", "CSV", "/NH"],
            capture_output=True,
            timeout=15,
            creationflags=_CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            check=False,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    # The "no tasks" line comes in the console code page ("ausgeführt"); the name is ASCII.
    return TRAY_EXE.lower() in (raw or b"").decode("ascii", errors="replace").lower()


def close_tray() -> None:
    """End the tray app and the server it started (/T); Agentus' own copy is no child of it."""
    try:
        subprocess.run(
            ["taskkill", "/F", "/T", "/IM", TRAY_EXE],
            capture_output=True,
            timeout=30,
            creationflags=_CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        log.warning("could not close the Ollama tray app", exc_info=True)


def installed_version() -> str | None:
    from app.runtime.ollama_own import runtime_root

    source = find_source(exclude=runtime_root())
    return clean_version(source.version) if source is not None else None


def _blocked() -> str | None:
    from app.runtime.ollama_own import download_running
    from app.settings.service import is_run_busy

    if is_run_busy():
        return "runtime.own.busy"
    if download_running():
        return "runtime.own.downloadRunning"
    return None


def _setup_dir() -> Path:
    from app.db.paths import local_app_data

    return local_app_data() / "runtime" / "ollama-setup"


def _log_path() -> Path:
    from app.db.paths import local_app_data

    return local_app_data() / "logs" / LOG_NAME


def _free_bytes(path: Path) -> int:
    probe = path
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    return shutil.disk_usage(probe).free


class OllamaRelease:
    """Hourly check for a new release; the update from download to the staged copy."""

    def __init__(
        self,
        *,
        fetch: Callable[[str | None], Release | None] = fetch_latest,
        installed: Callable[[], str | None] = installed_version,
        blocked: Callable[[], str | None] = _blocked,
        fetch_file: Callable[..., None] = download,
        install: Callable[[Path, Path], int] = run_installer,
        tray: Callable[[], bool] = tray_running,
        close: Callable[[], None] = close_tray,
        own: Callable[[], Any] | None = None,
        setup_dir: Callable[[], Path] = _setup_dir,
        log_path: Callable[[], Path] = _log_path,
        free_bytes: Callable[[Path], int] = _free_bytes,
        platform: str = sys.platform,
    ) -> None:
        self._fetch = fetch
        self._installed = installed
        self._blocked = blocked
        self._download = fetch_file
        self._install = install
        self._tray = tray
        self._close = close
        self._own = own or _own
        self._setup_dir = setup_dir
        self._log_path = log_path
        self._free = free_bytes
        self._platform = platform
        self._lock = threading.Lock()
        self._cancel = threading.Event()
        self._watching = False
        self.latest: Release | None = None
        self.installed: str | None = None
        self.checked_at: str | None = None
        self._checked_mono = 0.0
        self.job: UpgradeStatus | None = None

    # check

    def check(self, *, force: bool = False) -> Release | None:
        with self._lock:
            fresh = self.checked_at is not None and time.monotonic() - self._checked_mono < CHECK_SEC
            if fresh and not force:
                return self.latest
        installed = self._installed()
        latest = self._fetch(installed)
        with self._lock:
            self.installed = installed
            if latest is not None:
                before = self.latest.version if self.latest else None
                self.latest = latest
                if latest.version != before and is_newer(latest.version, installed):
                    log.info("Ollama %s is out; installed is %s", latest.version, installed or "none")
            self.checked_at = _now()
            self._checked_mono = time.monotonic()
        return latest

    def offer(self) -> str | None:
        """A release newer than the installed Ollama. None without an installed Ollama:
        cloud-only use needs none, and the hint would only nag."""
        with self._lock:
            latest, installed = self.latest, self.installed
        if latest is None or installed is None or not is_newer(latest.version, installed):
            return None
        return latest.version

    def watch(self) -> None:
        """First check shortly after the start, then every hour."""
        with self._lock:
            if self._watching:
                return
            self._watching = True

        def _loop() -> None:
            time.sleep(FIRST_CHECK_DELAY_SEC)
            while True:
                try:
                    self.check(force=True)
                except Exception:
                    log.exception("Ollama release check failed")
                time.sleep(CHECK_SEC)

        threading.Thread(target=_loop, name="ollama-release", daemon=True).start()

    # update

    def running(self) -> bool:
        with self._lock:
            return self.job is not None and self.job.phase in _RUNNING

    def start(self) -> UpgradeStatus:
        """Check once more, then download, verify, install and take over in the background."""
        if self._platform != "win32":
            raise UpgradeError("runtime.own.upgradeUnsupported")
        if self.running():
            raise UpgradeError("runtime.own.upgradeRunning")
        key = self._blocked()
        if key:
            raise UpgradeError(key)
        release = self.check(force=True)
        if release is None:
            raise UpgradeError("runtime.own.upgradeCheckFailed")
        if not self.offer():
            raise UpgradeError("runtime.own.upgradeNone")
        if not release.url or not release.sha256 or not release.size:
            # Only GitHub tells the hash; without it nothing is installed.
            raise UpgradeError("runtime.own.upgradeCheckFailed")
        part = self._setup_dir() / f"OllamaSetup-{release.version}.exe.part"
        have = part.stat().st_size if part.exists() else 0
        if self._free(self._setup_dir()) < max(0, release.size - have) + INSTALL_RESERVE + SPARE_BYTES:
            raise UpgradeError("runtime.own.upgradeDiskFull")
        status = UpgradeStatus(phase="download", version=release.version, completed=have, total=release.size)
        with self._lock:
            self.job = status
        self._cancel.clear()
        threading.Thread(target=self._run, args=(release,), name="ollama-upgrade", daemon=True).start()
        return status

    def cancel(self) -> None:
        """Stops a running download; the part stays and is continued next time."""
        with self._lock:
            if self.job is not None and self.job.phase == "download":
                self._cancel.set()

    def _phase(self, phase: Phase, **fields: Any) -> None:
        with self._lock:
            if self.job is not None:
                self.job = self.job.model_copy(update={"phase": phase, **fields})

    def _progress(self, done: int, total: int) -> None:
        with self._lock:
            if self.job is not None:
                self.job = self.job.model_copy(update={"completed": done, "total": total or self.job.total})

    def _run(self, release: Release) -> None:
        try:
            self._run_steps(release)
        except UpgradeCancelled:
            self._phase("cancelled")
            log.info("Ollama %s download stopped; the part stays for later", release.version)
        except UpgradeError as exc:
            self._phase("failed", error_key=exc.key, detail=exc.detail or None)
            log.warning("Ollama update to %s failed: %s %s", release.version, exc.key, exc.detail)
        except Exception as exc:
            self._phase("failed", error_key="runtime.own.upgradeInstall", detail=type(exc).__name__)
            log.exception("Ollama update to %s failed", release.version)

    def _run_steps(self, release: Release) -> None:
        assert release.url and release.sha256
        folder = self._setup_dir()
        part = folder / f"OllamaSetup-{release.version}.exe.part"
        setup = folder / f"OllamaSetup-{release.version}.exe"
        if not (setup.exists() and setup.stat().st_size == release.size):
            self._download(
                release.url, part, expected=release.size, should_stop=self._cancel.is_set, on_progress=self._progress
            )
            os.replace(part, setup)

        self._phase("verify", completed=None, total=None)
        if file_sha256(setup) != release.sha256:
            setup.unlink(missing_ok=True)
            raise UpgradeError("runtime.own.upgradeHash")

        key = self._blocked()
        if key:
            raise UpgradeError(key)
        log_path = self._log_path()
        self._phase("install", log_path=str(log_path))
        own = self._own()
        tray_before = self._tray()
        held = own.hold_for_installer()
        try:
            code = self._install(setup, log_path)
        finally:
            if not tray_before:
                self._close_tray_after_install()
            if held:
                own.release_after_installer()
            elif own.mode != "own":
                _start_external()
        if code != 0:
            raise UpgradeError("runtime.own.upgradeInstall", f"exit code {code}")
        now_installed = self._installed()
        with self._lock:
            self.installed = now_installed
        if clean_version(now_installed) != release.version:
            raise UpgradeError("runtime.own.upgradeNotInstalled", f"{now_installed} != {release.version}")
        setup.unlink(missing_ok=True)  # 2 GB; the installed Ollama is the source from here on

        staged = False
        if own.mode == "own":
            self._phase("adopt")
            from app.runtime.ollama_own import OwnRuntimeError

            busy = self._blocked()
            try:
                own.apply_update(run_busy=busy == "runtime.own.busy", download_running=busy == "runtime.own.downloadRunning")
            except OwnRuntimeError as exc:
                raise UpgradeError(exc.key) from exc
            staged = True
        self._phase("done", staged=staged)
        log.info("Ollama %s installed%s", release.version, "; Agentus switches at its next start" if staged else "")

    def _close_tray_after_install(self) -> None:
        """The installer starts the tray app (postinstall, nowait); it did not run before."""
        deadline = time.monotonic() + TRAY_WAIT_SEC
        while time.monotonic() < deadline:
            if self._tray():
                self._close()
                return
            time.sleep(1.0)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            latest = self.latest
            return {
                "latest_version": latest.version if latest else None,
                "latest_size_bytes": latest.size if latest else None,
                "latest_checked_at": self.checked_at,
                "upgrade": self.job,
            }


def _own():
    from app.runtime.ollama_own import get_own

    return get_own()


def _start_external() -> None:
    from app.runtime.ollama_own import _start_external as start

    start()


_instance: OllamaRelease | None = None
_instance_lock = threading.Lock()


def get_release() -> OllamaRelease:
    global _instance
    with _instance_lock:
        if _instance is None:
            _instance = OllamaRelease()
        return _instance


def set_release_for_tests(instance: OllamaRelease | None) -> None:
    global _instance
    with _instance_lock:
        _instance = instance
