import pytest


def launcher():
    import run
    return run


def test_personal_binds_only_to_loopback():
    assert launcher().binding(None) == ("127.0.0.1", 8000)


def test_family_binds_only_to_selected_home_ip():
    assert launcher().binding("192.168.0.15") == ("192.168.0.15", 8001)


@pytest.mark.parametrize("address", ["0.0.0.0", "8.8.8.8", "127.0.0.1", "169.254.10.3"])
def test_reject_public_or_unspecified(address):
    with pytest.raises(ValueError):
        launcher().binding(address)


def test_personal_output_folder_is_inside_project(tmp_path, monkeypatch):
    from pathlib import Path

    run = launcher()
    monkeypatch.delenv("AUDIODROP_MUSIC", raising=False)
    monkeypatch.chdir(tmp_path)
    assert run.music_directory() == Path(__file__).resolve().parents[1] / "Music"


def test_custom_music_folder_is_respected(tmp_path, monkeypatch):
    monkeypatch.setenv("AUDIODROP_MUSIC", str(tmp_path))
    assert launcher().music_directory() == tmp_path
