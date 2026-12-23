import os
import threading
import time

import pytest

from stoobly_agent.app.settings import Settings
from stoobly_agent.config.constants import env_vars
from stoobly_agent.config.data_dir import DATA_DIR_NAME


class TestSettingsWatchWhenDataDirIsMissing:

    @pytest.fixture(autouse=True)
    def isolate_env(self, monkeypatch):
        monkeypatch.delenv(env_vars.AGENT_SETTINGS_PATH, raising=False)

    def test_watch_creates_missing_settings_directory(self, tmp_path):
        # Instances are cached per path, so the global caches are left alone to avoid leaking into other tests
        context_dir_path = os.path.join(str(tmp_path), 'watched-context')
        settings = Settings.instance(context_dir_path)

        assert settings.watch() is True
        assert os.path.isdir(os.path.join(context_dir_path, DATA_DIR_NAME))


class TestSettingsLoadWhileFileIsBeingWritten:

    @pytest.fixture(autouse=True)
    def isolate_env(self, monkeypatch):
        monkeypatch.delenv(env_vars.AGENT_SETTINGS_PATH, raising=False)

    def test_load_picks_up_contents_soon_after_they_are_written(self, tmp_path):
        settings = Settings.instance(os.path.join(str(tmp_path), 'loaded-context'))
        settings.proxy.intercept.active = True
        settings.commit()
        with open(settings.path, 'r') as fp:
            contents = fp.read()
        settings.proxy.intercept.active = False

        # write() truncates the file first, so readers can see it empty
        with open(settings.path, 'w') as fp:
            def finish_write():
                fp.write(contents)
                fp.flush()

            timer = threading.Timer(0.1, finish_write)
            timer.start()
            start = time.monotonic()
            settings.load()
            elapsed = time.monotonic() - start
            timer.join()

        assert settings.proxy.intercept.active is True
        assert elapsed < 0.6
