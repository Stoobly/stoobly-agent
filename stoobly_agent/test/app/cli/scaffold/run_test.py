import os
import pytest
from unittest.mock import Mock, MagicMock, patch, mock_open

from stoobly_agent.app.cli.scaffold.run import iter_commands, run_options
from stoobly_agent.app.cli.scaffold.app_config import AppConfig


class TestIterCommands:
    """Test iter_commands function"""

    @pytest.fixture
    def mock_app(self):
        """Create a mock App instance"""
        mock_app = Mock()
        mock_app.app_dir_path = '/app'
        return mock_app

    @pytest.fixture
    def mock_command(self, mock_app):
        """Create a mock WorkflowRunCommand instance"""
        mock_command = Mock()
        mock_command.app = mock_app
        mock_command.service_config = Mock()
        mock_command.service_config.hostname = 'localhost'
        mock_command.service_config.port = 3000
        mock_command.service_config.scheme = 'http'
        mock_command.service_config.upstream_hostname = 'localhost'
        mock_command.service_config.upstream_port = 3000
        mock_command.service_config.upstream_scheme = 'http'
        mock_command.service_config.url = 'http://localhost:3000'
        mock_command.public_dir_path = '/app/public'
        mock_command.response_fixtures_path = '/app/fixtures'
        mock_command.openapi_specification_path = '/app/openapi.yaml'
        mock_command.lifecycle_hooks_path = '/app/hooks.sh'
        mock_command.normalize_path = Mock(side_effect=lambda x: x)
        return mock_command

    def test_iter_commands_empty_list(self):
        """Test iter_commands with empty command list"""
        called_before_entrypoint = False
        called_command = False

        def handle_before_entrypoint(*args):
            nonlocal called_before_entrypoint
            called_before_entrypoint = True

        def handle_command(*args):
            nonlocal called_command
            called_command = True

        iter_commands([], handle_before_entrypoint, handle_command)

        assert not called_before_entrypoint
        assert not called_command

    @patch('os.path.exists')
    def test_iter_commands_single_command(self, mock_exists, mock_command):
        """Test iter_commands with single command"""
        mock_exists.return_value = False  # All paths don't exist
        
        called_before_entrypoint = False
        called_command_count = 0

        def handle_command(cmd):
            nonlocal called_command_count
            called_command_count += 1

        iter_commands([mock_command], handle_command=handle_command)

        # Single command is both first and second-to-last, but before_entrypoint requires >= 2 commands
        assert called_command_count == 1

    @patch('os.path.exists')
    def test_iter_commands_multiple_commands(self, mock_exists, mock_command, mock_app):
        """Test iter_commands with multiple commands"""
        mock_exists.return_value = False  # All paths don't exist
        
        mock_command2 = Mock()
        mock_command2.app = mock_app
        mock_command2.service_config = Mock()
        mock_command2.service_config.hostname = 'api'
        mock_command2.service_config.port = 8000
        mock_command2.service_config.scheme = 'https'
        mock_command2.service_config.upstream_hostname = 'api'
        mock_command2.service_config.upstream_port = 8000
        mock_command2.service_config.upstream_scheme = 'https'

        called_before_entrypoint = False
        called_commands = []

        def handle_before_entrypoint(*args):
            nonlocal called_before_entrypoint
            called_before_entrypoint = True

        def handle_command(cmd):
            called_commands.append(cmd)

        iter_commands(
            [mock_command, mock_command2],
            handle_before_entrypoint,
            handle_command
        )

        assert called_before_entrypoint
        assert len(called_commands) == 2

    def test_iter_commands_before_entrypoint_receives_correct_paths(self, mock_command, mock_app, tmp_path):
        """Test handle_before_entrypoint receives correct path information"""
        # Create actual temporary directories
        public_dir = tmp_path / 'public'
        fixtures_dir = tmp_path / 'fixtures'
        openapi_file = tmp_path / 'openapi.yaml'
        hooks_file = tmp_path / 'hooks.sh'

        public_dir.mkdir()
        fixtures_dir.mkdir()
        openapi_file.touch()
        hooks_file.touch()

        mock_command.public_dir_path = str(public_dir)
        mock_command.response_fixtures_path = str(fixtures_dir)
        mock_command.openapi_specification_path = str(openapi_file)
        mock_command.lifecycle_hooks_path = str(hooks_file)
        mock_command.service_config.url = 'http://localhost:3000'

        received_args = []

        def handle_before_entrypoint(*args):
            received_args.extend(args)

        mock_command2 = Mock()
        mock_command2.app = mock_app
        mock_command2.service_config = Mock()
        mock_command2.service_config.hostname = 'localhost'
        mock_command2.service_config.port = 3000
        mock_command2.service_config.scheme = 'http'
        mock_command2.service_config.upstream_hostname = 'localhost'
        mock_command2.service_config.upstream_port = 3000
        mock_command2.service_config.upstream_scheme = 'http'
        mock_command2.service_config.url = None  # Skip path collection for second command

        # Use actual files which os.path.exists will find
        iter_commands(
            [mock_command, mock_command2],
            handle_before_entrypoint,
            None
        )

        assert len(received_args) == 5
        # Arguments are passed in this order: lifecycle_hooks_paths, openapi_specification_paths,
        # proxy_regular_upstreams, public_directory_paths, response_fixtures_paths
        lifecycle_hooks_paths, openapi_spec_paths, proxy_upstreams, public_dirs, fixtures = received_args
        
        assert '--lifecycle-hooks-path' in lifecycle_hooks_paths
        assert '--openapi-specification-path' in openapi_spec_paths
        assert '--public-dir-path' in public_dirs
        assert '--response-fixtures-path' in fixtures

    @patch('os.path.exists')
    def test_iter_commands_non_local_never_emits_proxy_regular_upstream(
        self, mock_exists, mock_app
    ):
        """Non-local forward never emits --proxy-regular-upstream, even with aliases."""
        mock_exists.return_value = False

        received_args = []

        def handle_before_entrypoint(*args):
            received_args.extend(args)

        mock_command = Mock()
        mock_command.app = mock_app
        mock_command.service_config = Mock()
        mock_command.service_config.local = False
        mock_command.service_config.hostname = 'www.google.com'
        mock_command.service_config.port = 443
        mock_command.service_config.scheme = 'https'
        mock_command.service_config.upstream_hostname = 'www.google.com'
        mock_command.service_config.upstream_port = 443
        mock_command.service_config.upstream_scheme = 'https'
        mock_command.service_config.url = 'https://www.google.com'
        mock_command.service_config.origins = [
            'https://www.google.com',
            'https://www.facebook.com',
        ]
        mock_command.service_config.origin_host_port_pairs = Mock(return_value=[
            ('www.google.com', 443, 'https'),
            ('www.facebook.com', 443, 'https'),
        ])
        mock_command.public_dir_path = '/nonexistent'
        mock_command.response_fixtures_path = '/nonexistent'
        mock_command.openapi_specification_path = None
        mock_command.lifecycle_hooks_path = '/nonexistent'

        mock_command2 = Mock()
        mock_command2.app = mock_app
        mock_command2.service_config = Mock()
        mock_command2.service_config.local = False
        mock_command2.service_config.url = None
        mock_command2.service_config.origins = []
        mock_command2.service_config.hostname = None
        mock_command2.service_config.upstream_hostname = None

        iter_commands([mock_command, mock_command2], handle_before_entrypoint, None)

        proxy_upstreams = received_args[2]
        assert proxy_upstreams == []
        assert '--proxy-regular-upstream' not in proxy_upstreams

    @patch('os.path.exists')
    def test_iter_commands_non_local_skips_even_when_upstream_differs(
        self, mock_exists, mock_app
    ):
        """Non-local forward does not bake --proxy-regular-upstream for hostname≠upstream."""
        mock_exists.return_value = False
        received_args = []

        def handle_before_entrypoint(*args):
            received_args.extend(args)

        mock_command = Mock()
        mock_command.app = mock_app
        mock_command.service_config = Mock()
        mock_command.service_config.local = False
        mock_command.service_config.hostname = 'frontend'
        mock_command.service_config.port = 3000
        mock_command.service_config.scheme = 'http'
        mock_command.service_config.upstream_hostname = 'backend'
        mock_command.service_config.upstream_port = 8080
        mock_command.service_config.upstream_scheme = 'http'
        mock_command.service_config.url = 'http://frontend:3000'
        mock_command.service_config.origins = ['http://frontend:3000']
        mock_command.public_dir_path = '/nonexistent'
        mock_command.response_fixtures_path = '/nonexistent'
        mock_command.openapi_specification_path = None
        mock_command.lifecycle_hooks_path = '/nonexistent'

        mock_command2 = Mock()
        mock_command2.app = mock_app
        mock_command2.service_config = Mock()
        mock_command2.service_config.local = False
        mock_command2.service_config.url = None
        mock_command2.service_config.origins = []
        mock_command2.service_config.hostname = None
        mock_command2.service_config.upstream_hostname = None

        iter_commands([mock_command, mock_command2], handle_before_entrypoint, None)

        assert received_args[2] == []

    @patch('os.path.exists')
    def test_iter_commands_local_emits_proxy_regular_upstream_to_host_docker_internal(
        self, mock_exists, mock_app
    ):
        """--local remaps public host:ports to the same host.docker.internal upstream."""
        mock_exists.return_value = False
        received_args = []

        def handle_before_entrypoint(*args):
            received_args.extend(args)

        mock_command = Mock()
        mock_command.app = mock_app
        mock_command.service_config = Mock()
        mock_command.service_config.local = True
        mock_command.service_config.url = 'http://local.stoobly.com:81'
        mock_command.service_config.origins = [
            'http://local.stoobly.com:81',
            'http://local.stoobly.com:80',
        ]
        mock_command.service_config.origin_host_port_pairs = Mock(return_value=[
            ('local.stoobly.com', 81, 'http'),
            ('local.stoobly.com', 80, 'http'),
        ])
        mock_command.service_config.hostname = 'local.stoobly.com'
        mock_command.service_config.port = 81
        mock_command.service_config.scheme = 'http'
        mock_command.service_config.upstream_hostname = 'host.docker.internal'
        mock_command.service_config.upstream_port = 80
        mock_command.service_config.upstream_scheme = 'http'
        mock_command.public_dir_path = '/nonexistent'
        mock_command.response_fixtures_path = '/nonexistent'
        mock_command.openapi_specification_path = None
        mock_command.lifecycle_hooks_path = '/nonexistent'

        mock_command2 = Mock()
        mock_command2.app = mock_app
        mock_command2.service_config = Mock()
        mock_command2.service_config.local = False
        mock_command2.service_config.url = None
        mock_command2.service_config.origins = []
        mock_command2.service_config.origin_host_port_pairs = Mock(return_value=[])
        mock_command2.service_config.hostname = None
        mock_command2.service_config.upstream_hostname = None

        iter_commands([mock_command, mock_command2], handle_before_entrypoint, None)

        proxy_upstreams = received_args[2]
        upstream_spec = 'http://host.docker.internal:80'
        assert f'local.stoobly.com:80={upstream_spec}' in proxy_upstreams
        assert f'local.stoobly.com:81={upstream_spec}' in proxy_upstreams
        # Destination is always upstream_port, never the public listen port.
        assert f'local.stoobly.com:81=http://host.docker.internal:81' not in proxy_upstreams

    @patch('os.path.exists')
    def test_iter_commands_containerized_path_normalization(self, mock_exists, mock_app, tmp_path):
        """Test containerized mode normalizes paths correctly"""
        # Create temporary directories
        app_dir = tmp_path / 'app'
        app_dir.mkdir()
        public_dir = app_dir / 'public'
        public_dir.mkdir()

        mock_app.app_dir_path = str(app_dir)

        mock_command = Mock()
        mock_command.app = mock_app
        mock_command.public_dir_path = str(public_dir)
        mock_command.response_fixtures_path = '/nonexistent'
        mock_command.openapi_specification_path = None
        mock_command.lifecycle_hooks_path = '/nonexistent'
        mock_command.service_config.hostname = 'localhost'
        mock_command.service_config.upstream_hostname = 'localhost'
        mock_command.service_config.url = 'http://localhost:3000'
        mock_command.normalize_path = Mock(side_effect=lambda x: x)

        # Mock os.path.exists to return True for public_dir
        mock_exists.side_effect = lambda path: path == str(public_dir)

        received_args = []

        def handle_before_entrypoint(*args):
            received_args.extend(args)

        mock_command2 = Mock()
        mock_command2.app = mock_app
        mock_command2.service_config = Mock()

        iter_commands([mock_command, mock_command2], handle_before_entrypoint, None, containerized=True)

        public_dirs = received_args[3]
        assert '--public-dir-path' in public_dirs

    @patch('os.path.exists')
    def test_iter_commands_skips_nonexistent_paths(self, mock_exists, mock_app):
        """Test iter_commands skips nonexistent file paths"""
        mock_exists.return_value = False  # All paths don't exist

        received_args = []

        def handle_before_entrypoint(*args):
            received_args.extend(args)

        mock_command = Mock()
        mock_command.app = mock_app
        mock_command.service_config = Mock()
        mock_command.service_config.hostname = 'localhost'
        mock_command.service_config.upstream_hostname = 'localhost'
        mock_command.service_config.url = 'http://localhost:3000'
        mock_command.public_dir_path = '/nonexistent/path'
        mock_command.response_fixtures_path = '/nonexistent/fixtures'
        mock_command.openapi_specification_path = '/nonexistent/openapi.yaml'
        mock_command.lifecycle_hooks_path = '/nonexistent/hooks.sh'

        mock_command2 = Mock()
        mock_command2.app = mock_app
        mock_command2.service_config = Mock()

        iter_commands([mock_command, mock_command2], handle_before_entrypoint, None)

        lifecycle_hooks, openapi_specs, proxy_upstreams, public_dirs, fixtures = received_args
        
        # All should be empty since paths don't exist
        assert len(lifecycle_hooks) == 0
        assert len(openapi_specs) == 0
        assert len(public_dirs) == 0
        assert len(fixtures) == 0

    def test_iter_commands_emits_path_origin_for_aliases(self, mock_app, tmp_path):
        """Alias origins get the same path:origin bindings as the primary URL."""
        public_dir = tmp_path / 'public'
        fixtures_dir = tmp_path / 'fixtures'
        openapi_file = tmp_path / 'openapi.yaml'
        hooks_file = tmp_path / 'hooks.sh'
        public_dir.mkdir()
        fixtures_dir.mkdir()
        openapi_file.touch()
        hooks_file.touch()

        primary = 'https://api.example.com'
        alias = 'https://api.staging.example.com'
        origins = [primary, alias]

        mock_command = Mock()
        mock_command.app = mock_app
        mock_command.service_config = Mock()
        mock_command.service_config.url = primary
        mock_command.service_config.origins = origins
        mock_command.service_config.origin_host_port_pairs = Mock(return_value=[
            ('api.example.com', 443, 'https'),
            ('api.staging.example.com', 443, 'https'),
        ])
        mock_command.service_config.hostname = 'api.example.com'
        mock_command.service_config.port = 443
        mock_command.service_config.scheme = 'https'
        mock_command.service_config.upstream_hostname = 'api.example.com'
        mock_command.service_config.upstream_port = 443
        mock_command.service_config.upstream_scheme = 'https'
        mock_command.public_dir_path = str(public_dir)
        mock_command.response_fixtures_path = str(fixtures_dir)
        mock_command.openapi_specification_path = str(openapi_file)
        mock_command.lifecycle_hooks_path = str(hooks_file)
        mock_command.normalize_path = Mock(side_effect=lambda x: x)

        mock_command2 = Mock()
        mock_command2.app = mock_app
        mock_command2.service_config = Mock()
        mock_command2.service_config.url = None
        mock_command2.service_config.origins = []
        mock_command2.service_config.origin_host_port_pairs = Mock(return_value=[])
        mock_command2.service_config.hostname = None

        received_args = []

        def handle_before_entrypoint(*args):
            received_args.extend(args)

        iter_commands([mock_command, mock_command2], handle_before_entrypoint, None)

        lifecycle_hooks, openapi_specs, proxy_upstreams, public_dirs, fixtures = received_args

        from stoobly_agent.app.cli.scaffold.run import _origin_match_pattern
        from stoobly_agent.app.proxy.utils.origin_path import origin_matches

        for origin in origins:
            pattern = _origin_match_pattern(origin)
            assert f"{public_dir}:{pattern}" in public_dirs
            assert f"{fixtures_dir}:{pattern}" in fixtures
            assert f"{openapi_file}:{pattern}" in openapi_specs
            assert f"{hooks_file}:{pattern}" in lifecycle_hooks
            assert origin_matches(pattern, origin)

        assert public_dirs.count('--public-dir-path') == 2
        assert fixtures.count('--response-fixtures-path') == 2
        # Forward mode never remaps aliases via --proxy-regular-upstream.
        assert proxy_upstreams == []

    def test_iter_commands_escapes_ipv6_origin_bindings(self, mock_app, tmp_path):
        """IPv6 origins are escaped so origin_matches treats brackets as literals."""
        public_dir = tmp_path / 'public'
        public_dir.mkdir()

        primary = 'https://[::1]'
        alias = 'https://[2001:db8::1]:8443'
        origins = [primary, alias]

        mock_command = Mock()
        mock_command.app = mock_app
        mock_command.service_config = Mock()
        mock_command.service_config.url = primary
        mock_command.service_config.origins = origins
        mock_command.service_config.origin_host_port_pairs = Mock(return_value=[
            ('::1', 443, 'https'),
            ('2001:db8::1', 8443, 'https'),
        ])
        mock_command.service_config.hostname = '::1'
        mock_command.service_config.port = 443
        mock_command.service_config.scheme = 'https'
        mock_command.service_config.upstream_hostname = 'upstream.example.com'
        mock_command.service_config.upstream_port = 443
        mock_command.service_config.upstream_scheme = 'https'
        mock_command.public_dir_path = str(public_dir)
        mock_command.response_fixtures_path = str(tmp_path / 'missing-fixtures')
        mock_command.openapi_specification_path = None
        mock_command.lifecycle_hooks_path = str(tmp_path / 'missing-hooks')
        mock_command.normalize_path = Mock(side_effect=lambda x: x)

        mock_command2 = Mock()
        mock_command2.app = mock_app
        mock_command2.service_config = Mock()
        mock_command2.service_config.url = None
        mock_command2.service_config.origins = []
        mock_command2.service_config.origin_host_port_pairs = Mock(return_value=[])
        mock_command2.service_config.hostname = None

        received_args = []

        def handle_before_entrypoint(*args):
            received_args.extend(args)

        iter_commands([mock_command, mock_command2], handle_before_entrypoint, None)

        _lifecycle, _openapi, _upstreams, public_dirs, _fixtures = received_args
        from stoobly_agent.app.cli.scaffold.run import _origin_match_pattern
        from stoobly_agent.app.proxy.utils.origin_path import (
          origin_matches,
          parse_origin_path_item,
        )

        for origin in origins:
            pattern = _origin_match_pattern(origin)
            binding = f"{public_dir}:{pattern}"
            assert binding in public_dirs
            _path, parsed_origin = parse_origin_path_item(binding)
            assert origin_matches(parsed_origin, origin)
            assert not origin_matches(parsed_origin, 'https://1')

class TestRunOptions:
    """Test run_options function"""

    @pytest.fixture
    def mock_app_config(self):
        """Create a mock AppConfig instance"""
        mock_config = Mock(spec=AppConfig)
        mock_config.proxy_port = 8080
        mock_config.ui_port = 9090
        return mock_config

    def test_run_options_base_options(self, mock_app_config):
        """Test run_options returns base options"""
        options = run_options(mock_app_config)

        assert '--proxy-port' in options
        assert '8080' in options
        assert '--ui-port' in options
        assert '9090' in options
        assert '--request-log-enable' in options
        assert '--settings-watch' in options
        assert '--ssl-insecure' in options

    def test_run_options_with_log_level(self, mock_app_config):
        """Test run_options includes log level when provided"""
        options = run_options(mock_app_config, log_level='debug')

        assert '--log-level' in options
        assert 'debug' in options

    def test_run_options_without_log_level(self, mock_app_config):
        """Test run_options without log level"""
        options = run_options(mock_app_config)

        assert '--log-level' not in options

    def test_run_options_with_proxy_regular_upstreams(self, mock_app_config):
        """Test run_options includes proxy regular upstreams"""
        proxy_upstreams = ['--proxy-regular-upstream', 'frontend:3000=http://backend:8080']
        options = run_options(mock_app_config, proxy_regular_upstreams=proxy_upstreams)

        assert '--proxy-regular-upstream' in options
        assert 'frontend:3000=http://backend:8080' in options

    def test_run_options_with_public_directory_paths(self, mock_app_config):
        """Test run_options includes public directory paths"""
        public_dirs = ['--public-dir-path', './public:http://localhost:3000']
        options = run_options(mock_app_config, public_directory_paths=public_dirs)

        assert '--public-dir-path' in options
        assert './public:http://localhost:3000' in options

    def test_run_options_with_response_fixtures_paths(self, mock_app_config):
        """Test run_options includes response fixtures paths"""
        fixtures = ['--response-fixtures-path', './fixtures:http://localhost:3000']
        options = run_options(mock_app_config, response_fixtures_paths=fixtures)

        assert '--response-fixtures-path' in options
        assert './fixtures:http://localhost:3000' in options

    def test_run_options_with_openapi_specification_paths(self, mock_app_config):
        """Test run_options includes openapi specification paths"""
        openapi_specs = ['--openapi-specification-path', './openapi.yaml:http://localhost:3000']
        options = run_options(mock_app_config, openapi_specification_paths=openapi_specs)

        assert '--openapi-specification-path' in options
        assert './openapi.yaml:http://localhost:3000' in options

    def test_run_options_with_lifecycle_hooks_paths(self, mock_app_config):
        """Test run_options includes lifecycle hooks paths"""
        hooks = ['--lifecycle-hooks-path', './hooks.sh:http://localhost:3000']
        options = run_options(mock_app_config, lifecycle_hooks_paths=hooks)

        assert '--lifecycle-hooks-path' in options
        assert './hooks.sh:http://localhost:3000' in options

    def test_run_options_with_all_extra_options(self, mock_app_config):
        """Test run_options with all extra options combined"""
        options = run_options(
            mock_app_config,
            log_level='info',
            proxy_regular_upstreams=['--proxy-regular-upstream', 'host:port=http://upstream:port'],
            public_directory_paths=['--public-dir-path', './public:http://localhost:3000'],
            response_fixtures_paths=['--response-fixtures-path', './fixtures:http://localhost:3000'],
            openapi_specification_paths=['--openapi-specification-path', './openapi.yaml:http://localhost:3000'],
            lifecycle_hooks_paths=['--lifecycle-hooks-path', './hooks.sh:http://localhost:3000']
        )

        # Base options
        assert '--proxy-port' in options
        assert '--ui-port' in options
        assert '--request-log-enable' in options
        assert '--settings-watch' in options
        assert '--ssl-insecure' in options

        # Log level
        assert '--log-level' in options
        assert 'info' in options

        # Extra options
        assert '--proxy-regular-upstream' in options
        assert '--public-dir-path' in options
        assert '--response-fixtures-path' in options
        assert '--openapi-specification-path' in options
        assert '--lifecycle-hooks-path' in options

    def test_run_options_order(self, mock_app_config):
        """Test run_options maintains consistent ordering"""
        options1 = run_options(mock_app_config, log_level='debug')
        options2 = run_options(mock_app_config, log_level='debug')

        assert options1 == options2

    def test_run_options_returns_list(self, mock_app_config):
        """Test run_options returns a list"""
        options = run_options(mock_app_config)

        assert isinstance(options, list)

    def test_run_options_empty_extra_options(self, mock_app_config):
        """Test run_options with empty extra_options dict"""
        options = run_options(mock_app_config, **{})

        # Base: --proxy-port, port, --ui-port, port, --request-log-enable, --settings-watch, --ssl-insecure
        assert len(options) == 7

    def test_run_options_with_none_extra_options(self, mock_app_config):
        """Test run_options handles None values in extra_options"""
        options = run_options(
            mock_app_config,
            log_level=None,
            proxy_regular_upstreams=None,
            public_directory_paths=None
        )

        # Should contain only base options
        assert '--log-level' not in options
        assert '--proxy-regular-upstream' not in options
        assert '--public-dir-path' not in options
