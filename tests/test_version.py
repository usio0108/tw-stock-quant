"""新版提醒；不連外。"""
import pytest

from backend.data_service import main, version


@pytest.fixture(autouse=True)
def local(tmp_path, monkeypatch):
    path = tmp_path / "pyproject.toml"
    path.write_text('[project]\nname = "x"\nversion = "0.9.0"\n', encoding="utf-8")
    monkeypatch.setattr(version, "LOCAL", path)
    version.status.cache_clear()
    yield
    version.status.cache_clear()


def remote(monkeypatch, value):
    monkeypatch.setattr(version, "_fetch", lambda: f'[project]\nversion = "{value}"\n')


@pytest.mark.parametrize("latest, update", [("0.10.0", True), ("0.9.1", True), ("0.9.0", False), ("0.8.9", False)])
def test_reports_only_a_higher_version(monkeypatch, latest, update):
    remote(monkeypatch, latest)
    assert main.get_version() == {"current": "0.9.0", "latest": latest, "update_available": update}


def test_unreachable_or_broken_answer_is_unknown_and_not_retried_at_once(monkeypatch):
    calls = []

    def broken():
        calls.append(1)
        raise OSError("離線")
    monkeypatch.setattr(version, "_fetch", broken)
    assert main.get_version()["latest"] is None and main.get_version()["update_available"] is False
    assert len(calls) == 1
    version.status.cache_clear()
    monkeypatch.setattr(version, "_fetch", lambda: "404: Not Found")
    assert main.get_version()["latest"] is None
