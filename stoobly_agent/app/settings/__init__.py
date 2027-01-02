import os
import time
import yaml

from stoobly_agent.config.constants import env_vars
from stoobly_agent.config.data_dir import DATA_DIR_NAME, DataDir
from stoobly_agent.config.source_dir import SourceDir
from stoobly_agent.lib.logger import Logger

LOG_ID = 'Settings'
SETTINGS_YML = 'settings.yml'

EMPTY_READ_RETRY_INTERVAL = 0.01
EMPTY_READ_TIMEOUT = 1.0

class Settings:
    _instances = None

    __data_dir: DataDir = None

    __cli_settings = None
    __proxy_settings = None
    __remote_settings = None
    __ui_settings = None

    __settings_file_path = None
    __schema_file_path = None

    __load_lock = False
    __watching = False

    def __init__(self, data_dir_path: str = None):
        if Settings._instances.get(data_dir_path):
            raise RuntimeError('Call instance() instead')

        self.__data_dir = DataDir.instance(data_dir_path)
        self.__detect_paths()

        self.__load_settings()

    @classmethod
    def instance(cls, data_dir_path: str = None):
        if not cls._instances:
            cls._instances = {}

        if not cls._instances.get(data_dir_path):
            cls._instances[data_dir_path] = cls(data_dir_path)

        return cls._instances[data_dir_path]

    @classmethod
    def handle_chdir(cls):
        '''
        Reloads data dir to be relative to new working directory
        '''
        DataDir.handle_chdir()

        if cls._instances and None in cls._instances:
            del cls._instances[None]

        return cls.instance()

    ### Statuses

    def is_debug(self):
        return os.environ.get(env_vars.LOG_LEVEL) == 'debug'

    ### Properties

    @property
    def cli(self):
        return self.__cli_settings

    @property
    def ui(self):
        return self.__ui_settings

    @property
    def path(self):
        return self.__settings_file_path

    @property
    def proxy(self):
        return self.__proxy_settings

    @property
    def remote(self):
        return self.__remote_settings

    def watch(self):
        """
        Start watching the settings file for changes and automatically reload when modified.
        
        Sets up a file system watcher using watchdog that monitors the settings.yml file.
        When the file is modified, it automatically triggers a reload of the settings with
        preserve_existing=True to merge changes rather than replace all settings.
        
        The reload mechanism:
        1. Uses a load lock to prevent concurrent reloads
        2. Reloads settings with preserve_existing=True to merge new values with existing ones
        3. If UI is active, publishes the settings change notification
        
        Returns:
            bool: True if watching was successfully started, False if already watching
        """
        if self.__watching:
            return False

        from watchdog.events import PatternMatchingEventHandler

        patterns = [SETTINGS_YML]
        ignore_patterns = None
        ignore_directories = False
        case_sensitive = True
        event_handler = PatternMatchingEventHandler(
            patterns=patterns, 
            ignore_patterns=ignore_patterns, 
            ignore_directories=ignore_directories, 
            case_sensitive=case_sensitive
        )
        event_handler.on_modified = self.__reload_settings

        from watchdog.observers import Observer
        observer = Observer()
        watch_dir = os.path.dirname(self.__settings_file_path)
        os.makedirs(watch_dir, exist_ok=True)

        observer.schedule(event_handler, watch_dir)
        observer.start()

        self.__watching = True

        return True

    ### Get

    def to_dict(self):
        if not self.__settings:
            self.__load_settings()

        return {
            **self.__settings,
            **{ 'cli': self.__cli_settings.to_dict() },
            **{ 'proxy': self.__proxy_settings.to_dict() },
            **{ 'remote': self.__remote_settings.to_dict() },
            **{ 'ui': self.__ui_settings.to_dict() },
        }

    def read(self):
        with open(self.__read_file_path(), 'r') as fp:
            return yaml.safe_load(fp)

    def validate(self) -> bool:
        """Validate the settings file against the schema.

        Returns:
            bool: True if the settings are valid, False otherwise.
        """
        import yamale

        try:
            schema = yamale.make_schema(self.__schema_file_path)
            data = yamale.make_data(self.__read_file_path())
            yamale.validate(schema, data)
        except yamale.YamaleError as e:
            for result in e.results:
                print(f"{result}\n")
            return False

        return True

    ### Set

    def commit(self):
        settings = self.to_dict()
        self.write(settings)

    def from_dict(self, settings: dict | None, preserve_existing: bool = False):
        self.__settings = settings
        if settings:
            from .cli_settings import CLISettings
            from .proxy_settings import ProxySettings
            from .remote_settings import RemoteSettings
            from .ui_settings import UISettings
            from mergedeep import merge

            if not preserve_existing:
                self.__cli_settings = CLISettings(settings.get('cli') or {})
                self.__proxy_settings = ProxySettings(settings.get('proxy') or {})
                self.__remote_settings = RemoteSettings(settings.get('remote') or {})
                self.__ui_settings = UISettings(settings.get('ui') or {})
            else:
                existing_cli = self.__cli_settings.to_dict() if self.__cli_settings else {}
                existing_proxy = self.__proxy_settings.to_dict() if self.__proxy_settings else {}
                existing_remote = self.__remote_settings.to_dict() if self.__remote_settings else {}
                existing_ui = self.__ui_settings.to_dict() if self.__ui_settings else {}

                self.__cli_settings = CLISettings(merge({}, existing_cli, settings.get('cli') or {}))
                self.__proxy_settings = ProxySettings(merge({}, existing_proxy, settings.get('proxy') or {}))
                self.__remote_settings = RemoteSettings(merge({}, existing_remote, settings.get('remote') or {}))
                self.__ui_settings = UISettings(merge({}, existing_ui, settings.get('ui') or {}))

    def load(self):
        """
        Manually reload settings from the settings file.
        
        This method reloads all settings from settings.yml, replacing existing settings
        with values from the file. Use this when you want to manually refresh settings
        without file watching enabled.
        
        Note: This replaces all settings (preserve_existing=False). For merging behavior,
        use from_dict() with preserve_existing=True.
        """
        self.__load_settings()

    def reset(self):
        self.__detect_paths()
        self.__create_default_file()

    def reset_and_load(self):
        self.reset()
        self.__load_settings()

    def write(self, contents):
        if not contents:
            return

        # Serialized up front to keep the time the file is empty or partial short
        serialized_contents = yaml.dump(contents, allow_unicode=True)

        with self.__file_lock():
            os.makedirs(os.path.dirname(self.__settings_file_path), exist_ok=True)

            with open(self.__settings_file_path, 'w') as fp:
                fp.write(serialized_contents)

    ### Helpers

    def __file_lock(self):
        from filelock import FileLock

        lock_file = f".{SETTINGS_YML}.lock"
        return FileLock(os.path.join(self.__data_dir.tmp_dir_path, lock_file))

    def __create_default_file(self):
        contents = ''
        with open(SourceDir.instance().settings_template_file_path, 'r') as fp:
            contents = fp.read()

        settings_dir_path = os.path.dirname(self.__settings_file_path)
        os.makedirs(settings_dir_path, exist_ok=True)

        # AGENT_SETTINGS_PATH can point anywhere, so only a .stoobly data dir gets a .gitignore
        if os.path.basename(settings_dir_path) == DATA_DIR_NAME:
            self.__data_dir.write_gitignore(settings_dir_path)

        with open(self.__settings_file_path, 'w') as fp:
            fp.write(contents)

    # Reads come from the template when the settings file has not been written yet
    def __read_file_path(self):
        if os.path.exists(self.__settings_file_path):
            return self.__settings_file_path

        return SourceDir.instance().settings_template_file_path

    def __detect_paths(self):
        self.__settings_file_path = os.environ.get(env_vars.AGENT_SETTINGS_PATH) or self.__data_dir.settings_file_path
        self.__schema_file_path = SourceDir.instance().schema_file_path

    def __load_settings(self, preserve_existing: bool = False):
        """
        Load settings from the settings.yml file.
        
        Reads the YAML settings file and applies the settings using from_dict().
        If the file appears empty, keeps retrying for up to EMPTY_READ_TIMEOUT seconds.
        write() truncates the file before writing, so a watcher often reads it in between.
        
        Args:
            preserve_existing (bool): If True, merges new settings with existing ones.
                                     If False, replaces all settings with new values.
                                     Defaults to False.
        """
        with open(self.__read_file_path(), 'r') as stream:
            try:
                settings = yaml.safe_load(stream)
                deadline = time.monotonic() + EMPTY_READ_TIMEOUT
                while not settings and time.monotonic() < deadline:
                    time.sleep(EMPTY_READ_RETRY_INTERVAL)
                    stream.seek(0)
                    settings = yaml.safe_load(stream)

                self.from_dict(settings, preserve_existing=preserve_existing)
            except yaml.YAMLError as exc:
                Logger.instance().error(exc)

    def __load_written_settings(self):
        """
        Merge in settings.yml once write() has finished, so a half-written file is not applied.

        Falls back to reading without the lock if the lock file can't be opened.
        """
        lock = None
        try:
            lock = self.__file_lock()
            lock.acquire()
        except OSError as e:
            Logger.instance(LOG_ID).debug(f"Reading settings without lock: {e}")

        try:
            self.__load_settings(preserve_existing=True)
        finally:
            if lock:
                lock.release()

    def __reload_settings(self, event):
        """
        Reload settings when the settings file is modified.
        
        This method is called automatically by the file system watcher when settings.yml
        is modified. It:
        1. Uses a load lock to prevent concurrent reloads
        2. Reloads settings with preserve_existing=True to merge changes with existing settings
        3. If the UI is active, publishes a settings modified notification
        
        The preserve_existing=True ensures that only changed values are updated while
        preserving other existing settings, which is important for hot-reloading during
        runtime without losing current state.
        
        Args:
            event: The file system event from watchdog (not used, but required by the API)
        """
        if not self.__load_lock:
            from stoobly_agent.app.proxy.utils.publish_change_service import publish_settings_modified

            self.__load_lock = True

            try:
                Logger.instance(LOG_ID).debug('Reloading settings')
                self.__load_written_settings()

                if self.__ui_settings.active:
                    publish_settings_modified(self.__settings)
            except Exception as e:
                # An uncaught error would end the watcher thread and stop all later reloads
                Logger.instance(LOG_ID).error(f"Failed to reload settings: {e}")
            finally:
                self.__load_lock = False
