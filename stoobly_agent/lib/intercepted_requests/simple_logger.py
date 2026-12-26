
from stoobly_agent.config.data_dir import DataDir
from stoobly_agent.lib.intercepted_requests.logger import InterceptedRequestsLogger


class SimpleInterceptedRequestsLogger(InterceptedRequestsLogger):
    """Non-scaffold request logger. File path: {dir_path}/tmp/logs/requests.json"""

    @classmethod
    def _get_file_path(cls, data_dir_path: str = None, workflow: str = None, namespace: str = None, workflow_namespace=None) -> str:
        """Return the simple (non-scaffold) log file path.

        set_file_path override always wins (tests/CLI fixtures). Otherwise an
        explicit data_dir_path recomputes. Else fall back to the last
        enable_logger_file path, then the default DataDir.
        """
        base = InterceptedRequestsLogger
        if base._file_path is not None:
            return base._file_path

        if data_dir_path:
            dir_path = DataDir.instance(data_dir_path).path
            return f"{dir_path}/tmp/logs/requests.json"

        if base._active_file_path is not None:
            return base._active_file_path

        dir_path = DataDir.instance().path
        return f"{dir_path}/tmp/logs/requests.json"

    @classmethod
    def _get_log_path_message(cls, data_dir_path: str = None, workflow: str = None, namespace: str = None, workflow_namespace=None) -> str:
        """Return the print message for the simple log file path."""
        file_path = cls._get_file_path(data_dir_path=data_dir_path)
        return f"Requests log path: {file_path}"

    @classmethod
    def _get_log_path_details(cls, data_dir_path: str = None, workflow: str = None, namespace: str = None, workflow_namespace=None) -> dict:
        """Return the simple log file path."""
        return {'path': cls._get_file_path(data_dir_path=data_dir_path)}
