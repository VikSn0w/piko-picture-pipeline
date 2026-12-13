"""The .env loader: simple KEY=VALUE lines, the real environment wins, no surprises."""

import os

from backend import config


def test_values_are_read_and_the_environment_wins(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("# comment\n\nPONY_X_ONE=1\nexport PONY_X_TWO = \"two words\"\nPONY_X_THREE='3'\nPONY_X_KEEP=from-file\nno equals sign\n")
    monkeypatch.setenv("PONY_X_KEEP", "from-shell")
    names = ("PONY_X_ONE", "PONY_X_TWO", "PONY_X_THREE")
    for name in names:
        monkeypatch.delenv(name, raising=False)
    config.load_env_file(env)
    assert os.environ["PONY_X_ONE"] == "1"
    assert os.environ["PONY_X_TWO"] == "two words"
    assert os.environ["PONY_X_THREE"] == "3"
    assert os.environ["PONY_X_KEEP"] == "from-shell"
    for name in names:
        monkeypatch.delenv(name)


def test_a_missing_file_is_fine_and_tests_ignore_the_real_env():
    config.load_env_file(config.ROOT / "does-not-exist.env")
    assert config.ADMIN_USERNAME == "admin" and config.GPU_SSH_HOST == "gpu-node"
