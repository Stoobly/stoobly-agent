import os
import threading
import time
from typing import Tuple
from unittest.mock import patch

import pytest
import yaml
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


def create_settings(tmp_path) -> Tuple[Settings, str]:
    """Return settings with intercept inactive, and settings.yml contents that activate it."""
    settings = Settings.instance(os.path.join(str(tmp_path), 'context'))
    settings.proxy.intercept.active = True
    settings.commit()
    with open(settings.path, 'r') as fp:
        contents = fp.read()
    settings.proxy.intercept.active = False
    return settings, contents


def write_without_lock(settings: Settings, contents: str) -> None:
    """Write settings.yml like an editor would."""
    with open(settings.path, 'w') as fp:
        fp.write(contents)


def settings_file_lock(tmp_path) -> FileLock:
    """Return the lock that Settings.write() holds."""
    tmp_dir_path = DataDir.instance(os.path.join(str(tmp_path), 'context')).tmp_dir_path
    return FileLock(os.path.join(tmp_dir_path, '.settings.yml.lock'))


def wait_for_active(settings: Settings, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while not settings.proxy.intercept.active and time.monotonic() < deadline:
        time.sleep(0.01)
    return settings.proxy.intercept.active


class TestSettingsLoadWhileFileIsBeingWritten:

    @pytest.fixture(autouse=True)
    def isolate_env(self, monkeypatch):
        monkeypatch.delenv(env_vars.AGENT_SETTINGS_PATH, raising=False)

    def test_load_picks_up_contents_soon_after_they_are_written(self, tmp_path):
        settings, contents = create_settings(tmp_path)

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

    def test_load_rewinds_after_reading_comment_only_file(self, tmp_path):
        settings, contents = create_settings(tmp_path)

        # If seek(0) is omitted, the first read leaves the stream past the
        # end of the shorter replacement file and retries cannot see it.
        write_without_lock(settings, '#' + ' ' * len(contents.encode('utf-8')) + '\n')
        first_read = threading.Event()
        write_finished = threading.Event()
        safe_load = yaml.safe_load

        def load_and_signal(stream):
            result = safe_load(stream)
            if not first_read.is_set():
                assert result is None
                first_read.set()
                assert write_finished.wait(5)
            return result

        def finish_write():
            if first_read.wait(5):
                write_without_lock(settings, contents)
                write_finished.set()

        writer = threading.Thread(target=finish_write, daemon=True)
        writer.start()
        try:
            # Synchronize with the first real YAML read rather than guessing
            # how long it takes a thread to start on a busy CI runner.
            with patch.object(yaml, 'safe_load', side_effect=load_and_signal):
                settings.load()
        finally:
            writer.join(5)

        assert not writer.is_alive()
        assert settings.proxy.intercept.active is True

    def test_load_gives_up_on_file_that_stays_empty(self, tmp_path):
        settings, _ = create_settings(tmp_path)
        settings.proxy.intercept.active = True
        write_without_lock(settings, '')

        # Loaded in a daemon thread so a missing time limit fails the test instead of hanging it
        thread = threading.Thread(target=settings.load, daemon=True)
        thread.start()
        thread.join(5)

        assert not thread.is_alive()
        assert settings.proxy.intercept.active is True

    def test_write_waits_for_lock(self, tmp_path):
        settings, contents = create_settings(tmp_path)

        with settings_file_lock(tmp_path):
            thread = threading.Thread(target=settings.write, args=({'proxy': {}},), daemon=True)
            thread.start()
            thread.join(0.3)
            assert thread.is_alive()
            with open(settings.path, 'r') as fp:
                assert fp.read() == contents

        thread.join(5)
        assert settings.read() == {'proxy': {}}

    def test_watch_ignores_partial_contents(self, tmp_path):
        settings, contents = create_settings(tmp_path)
        settings.watch()

        with settings_file_lock(tmp_path), open(settings.path, 'w') as fp:
            fp.write('proxy: data')
            fp.flush()
            # Longer than EMPTY_READ_TIMEOUT, the watcher should keep waiting for the lock
            time.sleep(1.3)
            fp.seek(0)
            fp.write(contents)

        assert wait_for_active(settings) is True

    def test_watch_does_not_reload_while_file_is_locked(self, tmp_path):
        settings, contents = create_settings(tmp_path)
        settings.watch()

        with settings_file_lock(tmp_path):
            write_without_lock(settings, contents)
            time.sleep(0.5)
            assert settings.proxy.intercept.active is False

        assert wait_for_active(settings) is True

    def test_watch_reloads_when_lock_file_cannot_be_opened(self, tmp_path):
        settings, contents = create_settings(tmp_path)
        settings.watch()

        with patch.object(FileLock, 'acquire', side_effect=PermissionError('lock')) as mock_acquire:
            write_without_lock(settings, contents)
            assert wait_for_active(settings) is True

        mock_acquire.assert_called()

    def test_watch_continues_after_invalid_contents(self, tmp_path):
        settings, contents = create_settings(tmp_path)
        settings.watch()

        write_without_lock(settings, 'proxy: data')
        time.sleep(0.3)
        assert settings.proxy.intercept.active is False

        write_without_lock(settings, contents)
        assert wait_for_active(settings) is True

    @pytest.mark.parametrize('ui_active', [True, False])
    def test_watch_notifies_ui_only_when_active(self, tmp_path, ui_active):
        settings, contents = create_settings(tmp_path)
        settings.ui.active = ui_active
        contents_dict = yaml.safe_load(contents)
        contents_dict['ui']['active'] = ui_active
        published = threading.Event()

        with patch(
            'stoobly_agent.app.proxy.utils.publish_change_service.publish_settings_modified',
            side_effect=lambda value: published.set(),
        ):
            settings.watch()
            write_without_lock(settings, yaml.dump(contents_dict))
            assert wait_for_active(settings) is True
            assert published.wait(5 if ui_active else 0.3) is ui_active


class TestSettingsWrite:

    @pytest.fixture(autouse=True)
    def isolate_env(self, monkeypatch):
        monkeypatch.delenv(env_vars.AGENT_SETTINGS_PATH, raising=False)

    def test_write_keeps_non_english_characters_readable(self, tmp_path):
        settings, _ = create_settings(tmp_path)

        settings.write({'note': 'café'})

        with open(settings.path, 'r') as fp:
            assert 'café' in fp.read()
