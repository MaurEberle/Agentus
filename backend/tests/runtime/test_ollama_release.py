"""Newest Ollama release: checked online, downloaded, verified, installed, taken over (2026-12-09)."""

from __future__ import annotations

import hashlib
import time
from pathlib import Path

import httpx
import pytest

from app.runtime import ollama_release
from app.runtime.ollama_release import OllamaRelease, Release, UpgradeError, fetch_latest
from tests.runtime.test_ollama_own import Harness, make_source

SETUP = b"MZ fake Ollama installer"
SHA = hashlib.sha256(SETUP).hexdigest()
NEW = Release(version="0.40.22", url="https://github.com/x/OllamaSetup.exe", size=len(SETUP), sha256=SHA)


@pytest.fixture(autouse=True)
def _short_tray_wait(monkeypatch) -> None:
    monkeypatch.setattr(ollama_release, "TRAY_WAIT_SEC", 0.2)


def _mock(monkeypatch, handler) -> None:
    monkeypatch.setattr(ollama_release, "client", lambda **_: httpx.Client(transport=httpx.MockTransport(handler)))


def test_github_names_version_size_and_hash_of_the_installer(monkeypatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "api.github.com"
        assets = [
            {"name": "ollama-windows-amd64.zip", "size": 1, "digest": "sha256:" + "0" * 64},
            {"name": "OllamaSetup.exe", "size": 2028000000, "digest": "sha256:" + "A" * 64, "browser_download_url": "https://github.com/o/OllamaSetup.exe"},
        ]
        return httpx.Response(200, json={"tag_name": "v0.40.22", "prerelease": False, "draft": False, "assets": assets})

    _mock(monkeypatch, handler)
    assert fetch_latest("0.40.21") == Release(
        version="0.40.22", url="https://github.com/o/OllamaSetup.exe", size=2028000000, sha256="a" * 64
    )


def test_without_github_ollamas_update_service_tells_the_version(monkeypatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.github.com":
            return httpx.Response(403, json={"message": "API rate limit exceeded"})
        assert request.url.params["version"] == "0.40.10"
        return httpx.Response(200, json={"url": "https://github.com/ollama/ollama/releases/download/v0.40.21/OllamaSetup.exe"})

    _mock(monkeypatch, handler)
    assert fetch_latest("0.40.10") == Release(
        version="0.40.21", url="https://github.com/ollama/ollama/releases/download/v0.40.21/OllamaSetup.exe"
    )

    def current(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403) if request.url.host == "api.github.com" else httpx.Response(204)

    _mock(monkeypatch, current)
    assert fetch_latest("0.40.21") == Release(version="0.40.21")  # 204: nothing newer


class FakeOwn:
    def __init__(self, mode: str = "own") -> None:
        self.mode = mode
        self.calls: list[str] = []

    def hold_for_installer(self) -> bool:
        self.calls.append("hold")
        return self.mode == "own"

    def release_after_installer(self) -> None:
        self.calls.append("release")

    def apply_update(self, *, run_busy: bool, download_running: bool) -> str:
        self.calls.append("apply")
        return NEW.version


class Setup:
    """An OllamaRelease whose network, installer and tray app are stand-ins."""

    def __init__(self, tmp_path: Path, *, release: Release | None = NEW, installer_code: int = 0, data: bytes = SETUP) -> None:
        self.installed = "0.40.21"
        self.tray = [False]
        self.closed = 0
        self.own = FakeOwn()
        self.blocked: str | None = None
        self.free = 1 << 50
        self.installs: list[Path] = []
        self.release = release
        self.code = installer_code
        self.data = data
        self.folder = tmp_path / "setup"
        self.updater = OllamaRelease(
            fetch=lambda installed: self.release,
            installed=lambda: self.installed,
            blocked=lambda: self.blocked,
            fetch_file=self._download,
            install=self._install,
            tray=lambda: self.tray[-1],
            close=self._close,
            own=lambda: self.own,
            setup_dir=lambda: self.folder,
            log_path=lambda: tmp_path / "logs" / "ollama-update.log",
            free_bytes=lambda path: self.free,
            platform="win32",
        )

    def _download(self, url, dest: Path, *, expected, should_stop, on_progress) -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        if should_stop():
            raise ollama_release.UpgradeCancelled
        dest.write_bytes(self.data)
        on_progress(len(self.data), expected)

    def _install(self, exe: Path, log_path: Path) -> int:
        self.installs.append(exe)
        self.own.calls.append("install")
        if self.code == 0:
            self.installed = NEW.version
            self.tray.append(True)  # the installer starts the tray app (postinstall)
        return self.code

    def _close(self) -> None:
        self.closed += 1
        self.own.calls.append("close tray")
        self.tray.append(False)

    def wait(self) -> ollama_release.UpgradeStatus:
        deadline = time.monotonic() + 10
        while self.updater.running() and time.monotonic() < deadline:
            time.sleep(0.02)
        assert self.updater.job is not None
        return self.updater.job


def test_a_newer_release_is_offered_only_next_to_an_installed_ollama(tmp_path: Path) -> None:
    setup = Setup(tmp_path)
    setup.updater.check(force=True)
    assert setup.updater.offer() == "0.40.22"
    assert setup.updater.snapshot()["latest_version"] == "0.40.22"
    setup.installed = None
    setup.updater.check(force=True)
    assert setup.updater.offer() is None  # cloud only: no hint
    setup.installed = "0.40.22"
    setup.updater.check(force=True)
    assert setup.updater.offer() is None


def test_the_update_downloads_checks_installs_and_stages_the_copy(tmp_path: Path) -> None:
    setup = Setup(tmp_path)
    status = setup.updater.start()
    assert (status.phase, status.version, status.total) == ("download", "0.40.22", len(SETUP))
    job = setup.wait()
    assert (job.phase, job.staged, job.error_key) == ("done", True, None)
    # stopped before the installer ends every ollama.exe, started again after; tray app closed again
    assert setup.own.calls == ["hold", "install", "close tray", "release", "apply"]
    assert setup.installs == [tmp_path / "setup" / "OllamaSetup-0.40.22.exe"]
    assert not any(setup.folder.iterdir())  # 2 GB installer removed once installed


def test_a_tray_app_that_ran_before_keeps_running(tmp_path: Path) -> None:
    setup = Setup(tmp_path)
    setup.tray = [True]
    setup.updater.start()
    assert setup.wait().phase == "done"
    assert setup.closed == 0


def test_an_installer_with_another_hash_is_not_run(tmp_path: Path) -> None:
    setup = Setup(tmp_path, data=b"tampered")
    setup.updater.start()
    job = setup.wait()
    assert (job.phase, job.error_key) == ("failed", "runtime.own.upgradeHash")
    assert setup.installs == [] and "hold" not in setup.own.calls
    assert not (setup.folder / "OllamaSetup-0.40.22.exe").exists()


def test_a_failing_installer_restarts_the_copy_and_says_so(tmp_path: Path) -> None:
    setup = Setup(tmp_path, installer_code=5)
    setup.updater.start()
    job = setup.wait()
    assert (job.phase, job.error_key, job.detail) == ("failed", "runtime.own.upgradeInstall", "exit code 5")
    assert setup.own.calls == ["hold", "install", "release"]


def test_the_update_waits_for_runs_space_and_a_hash(tmp_path: Path) -> None:
    setup = Setup(tmp_path)
    setup.blocked = "runtime.own.busy"
    with pytest.raises(UpgradeError) as caught:
        setup.updater.start()
    assert caught.value.key == "runtime.own.busy"
    setup.blocked = None
    setup.free = 10
    with pytest.raises(UpgradeError) as caught:
        setup.updater.start()
    assert caught.value.key == "runtime.own.upgradeDiskFull"
    setup.free = 1 << 50
    setup.release = Release(version="0.40.22", url="https://ollama.com/x/OllamaSetup.exe")  # no hash: ollama.com only
    with pytest.raises(UpgradeError) as caught:
        setup.updater.start()
    assert caught.value.key == "runtime.own.upgradeCheckFailed"
    setup.release = Release(version="0.40.21")
    with pytest.raises(UpgradeError) as caught:
        setup.updater.start()
    assert caught.value.key == "runtime.own.upgradeNone"
    other = Setup(tmp_path)
    other.updater._platform = "linux"
    with pytest.raises(UpgradeError) as caught:
        other.updater.start()
    assert caught.value.key == "runtime.own.upgradeUnsupported"


def test_a_stopped_download_keeps_its_part(tmp_path: Path) -> None:
    setup = Setup(tmp_path)
    setup.updater.job = ollama_release.UpgradeStatus(phase="download", version="0.40.22")
    setup.updater.cancel()
    setup.updater._run(NEW)  # the thread, with cancel set during the download
    assert setup.updater.job.phase == "cancelled"
    assert setup.installs == [] and setup.own.calls == []


def test_the_external_ollama_is_started_again_after_the_installer(tmp_path: Path, monkeypatch) -> None:
    setup = Setup(tmp_path)
    setup.own = FakeOwn(mode="external")
    started: list[int] = []
    monkeypatch.setattr(ollama_release, "_start_external", lambda: started.append(1))
    setup.updater.start()
    job = setup.wait()
    assert (job.phase, job.staged) == ("done", False)  # no copy to take over
    assert started == [1] and "apply" not in setup.own.calls


def test_the_own_copy_waits_out_the_installer_without_counting_a_crash(tmp_path: Path) -> None:
    harness = Harness(tmp_path, make_source(tmp_path))
    own = harness.boot()
    assert own.hold_for_installer() is True
    assert own.state == "starting" and harness.procs[-1].returncode is not None
    own.supervise_once()
    assert len(harness.spawned) == 1  # stopped on purpose: no restart, no "crashed"
    own.release_after_installer()
    assert (own.state, own.message_key, len(harness.spawned)) == ("running", None, 2)
    assert own.hold_for_installer() is True
    own.shutdown()
    own.release_after_installer()
    assert own.state == "stopped" and len(harness.spawned) == 2  # Agentus ended meanwhile


def test_the_routes_report_and_refuse(client, monkeypatch, tmp_path: Path) -> None:
    from app.runtime.ollama_own import OwnOllama, set_own_for_tests

    set_own_for_tests(OwnOllama(tmp_path / "runtime", find=lambda: None, fallback=lambda: None, port=lambda: 45678))
    setup = Setup(tmp_path)
    ollama_release.set_release_for_tests(setup.updater)
    try:
        setup.updater.check(force=True)
        body = client.get("/api/runtime/ollama").json()
        assert (body["latestVersion"], body["upgradeVersion"], body["latestSizeBytes"]) == ("0.40.22", "0.40.22", len(SETUP))
        setup.blocked = "runtime.own.downloadRunning"
        response = client.post("/api/runtime/ollama/upgrade")
        assert response.status_code == 409 and response.json()["messageKey"] == "runtime.own.downloadRunning"
        setup.blocked = None
        body = client.post("/api/runtime/ollama/upgrade").json()
        assert body["upgrade"]["version"] == "0.40.22"
        setup.wait()
        body = client.get("/api/runtime/ollama").json()
        assert body["upgrade"]["phase"] == "done"
        assert (body["installedVersion"], body["upgradeVersion"]) == ("0.40.22", None)  # no stale "0.40.21"
    finally:
        ollama_release.set_release_for_tests(None)
        set_own_for_tests(None)
