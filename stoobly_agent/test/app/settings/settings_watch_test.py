import os
import threading
import time

import pytest
from filelock import FileLock

from stoobly_agent.app.settings import Settings
from stoobly_agent.config.constants import env_vars
from stoobly_agent.config.data_dir import DATA_DIR_NAME, DataDir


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

    def test_watch_ignores_partial_contents(self, tmp_path):
        context_dir_path = os.path.join(str(tmp_path), 'partial-context')
        settings = Settings.instance(context_dir_path)
        settings.proxy.intercept.active = True
        settings.commit()
        with open(settings.path, 'r') as fp:
            contents = fp.read()
        settings.proxy.intercept.active = False
        settings.watch()

        # Same lock file as write()
        lock_path = os.path.join(DataDir.instance(context_dir_path).tmp_dir_path, '.settings.yml.lock')
        with FileLock(lock_path), open(settings.path, 'w') as fp:
            fp.write('proxy: data')
            fp.flush()
            # Longer than EMPTY_READ_TIMEOUT, the watcher should keep waiting for the lock
            time.sleep(1.3)
            fp.seek(0)
            fp.write(contents)

        deadline = time.monotonic() + 5
        while not settings.proxy.intercept.active and time.monotonic() < deadline:
            time.sleep(0.01)
        assert settings.proxy.intercept.active is True

    def test_watch_continues_after_invalid_contents(self, tmp_path):
        settings = Settings.instance(os.path.join(str(tmp_path), 'invalid-context'))
        settings.proxy.intercept.active = True
        settings.commit()
        with open(settings.path, 'r') as fp:
            contents = fp.read()
        settings.proxy.intercept.active = False
        settings.watch()

        # Written without the lock, like an editor would
        with open(settings.path, 'w') as fp:
            fp.write('proxy: data')
        time.sleep(0.3)
        assert settings.proxy.intercept.active is False

        with open(settings.path, 'w') as fp:
            fp.write(contents)

        deadline = time.monotonic() + 5
        while not settings.proxy.intercept.active and time.monotonic() < deadline:
            time.sleep(0.01)
        assert settings.proxy.intercept.active is True
