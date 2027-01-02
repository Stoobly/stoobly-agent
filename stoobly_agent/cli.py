import click
import errno
import json
import os
import pdb
import socket
import sys

from stoobly_agent.app.cli.helpers.handle_mock_service import RAW_FORMAT
from stoobly_agent.app.cli.helpers.validations import validate_project_key, validate_report_key, validate_scenario_key
from stoobly_agent.app.cli.scaffold.constants import WORKFLOW_NAME_ENV
from stoobly_agent.config.constants import env_vars, mode, test_filter, test_output_level, test_strategy
from stoobly_agent.config.data_dir import DataDir
from stoobly_agent.lib.logger import Logger
from stoobly_agent.lib.utils.conditional_decorator import ConditionalDecorator
from .app.cli import MainGroup
from .app.cli.helpers.feature_flags import is_local as feature_is_local, is_remote as feature_is_remote
from .app.cli.helpers.handle_replay_service import BODY_FORMAT, JSON_FORMAT
from .app.settings import Settings
from .lib import logger

try:
    settings: Settings = Settings.instance()
except FileNotFoundError as e:
    Logger.instance('Settings').error(e)
    sys.exit(1)
is_remote = feature_is_remote(settings)
is_local = feature_is_local(settings)

CONNECTION_STRATEGIES = ['eager', 'lazy']
CONTEXT_SETTINGS = dict(help_option_names=['-h', '--help'])

@click.version_option()
@click.group(
    cls=MainGroup,
    context_settings=CONTEXT_SETTINGS,
    epilog="Run 'stoobly-agent COMMAND --help' for more information on a command.",
)
@click.pass_context
def main(ctx):
  ctx.terminal_width = 256

if settings.cli.features.exec:
    from .app.cli.decorators.exec import ExecDecorator
    ExecDecorator(main).decorate()

@main.command(
    help="Initialize a new context"
)
def init(**kwargs):
    DataDir.instance().create()
    settings.reset_and_load()

@main.command(
    help="Describe configuration"
)
def describe(**kwargs):
    data_dir = DataDir.instance()
    all_settings = Settings.instance().to_dict()
    output = {
        'context_dir_path': data_dir.context_dir_path,
        'settings': {
            'proxy': all_settings['proxy'],
            'ui': all_settings['ui'],
        },
    }
    print(json.dumps(output, indent=2, sort_keys=True))

@main.command(
    help="Run proxy and/or UI",
)
@ConditionalDecorator(lambda f: click.option('--api-url', help='API URL.')(f), is_remote)
@click.option(
  '--ca-certs-dir-path',
  default=None,
  type=click.Path(exists=True, file_okay=False, dir_okay=True),
  help='Path to ca certs directory used to sign SSL certs.'
)
@click.option('--certs', multiple=True, help='''
  SSL certificates of the form "[domain=]path". The domain may include a wildcard, and is equal to "*" if not specified. The file at path is a certificate in PEM format. If a private key is included in the
  PEM, it is used, else the default key in the conf dir is used. The PEM file should contain the full certificate chain, with the leaf certificate as the first entry. May be passed multiple times.
''')
@click.option('--cert-passphrase', help='''
  Passphrase for decrypting the private key provided in the --cert option. Note that passing cert_passphrase on the command line makes your passphrase visible in your system's process list. Specify it in
  config.yaml to avoid this.
''')
@click.option('--connection-strategy', help=', '.join(CONNECTION_STRATEGIES), type=click.Choice(CONNECTION_STRATEGIES))
@click.option(
  '--context-dir-path',
  default=None,
  type=click.Path(exists=True, file_okay=False, dir_okay=True),
  help='Path to context directory.'
)
@click.option('--detached', type=click.Path(), help='Run in detached mode and redirect output to the specified file path.')
@click.option('--flow-detail', default='1', type=click.Choice(['0', '1', '2', '3', '4']), help='''
  The display detail level for flows in mitmdump: 0 (quiet) to 4 (very verbose).
  0: no output
  1: shortened request URL with response status code
  2: full request URL with response status code and HTTP headers
  3: 2 + truncated response content, content of WebSocket and TCP messages (content_view_lines_cutoff: 512)
  4: 3 + nothing is truncated
''')
@click.option('--headless', is_flag=True, default=False, help='Disable starting UI.')
@click.option('--intercept', is_flag=True, default=False, help='Enable intercept on run.')
@click.option('--intercept-mode', type=click.Choice(mode.options), help='Set intercept mode.')
@click.option('--log-level', default=logger.INFO, type=click.Choice([logger.DEBUG, logger.INFO, logger.WARNING, logger.ERROR]), help='''
    Log levels can be "debug", "info", "warning", or "error"
''')
@click.option(
  '--lifecycle-hooks-path',
  multiple=True,
  help='Path to lifecycle hooks script. Can take the form <FILE-PATH>[:<ORIGIN>].'
)
@click.option('--openapi-specification-path', multiple=True, help='Path to OpenAPI specification file. Can take the form <FILE-PATH>[:<ORIGIN>].')
@click.option('--proxy-host', default='0.0.0.0', help='Address to bind proxy to.')
@click.option('--proxyless', is_flag=True, default=False, help='Disable starting proxy.')
@click.option('--proxy-mode', default="regular", help='''
  Proxy mode can be "regular" or "reverse:SPEC". 
  For reverse proxy mode, SPEC is host specification
  in the form of "http[s]://host[:port]".
''')
@click.option('--proxy-port', default=8080, type=click.IntRange(1, 65535), help='Proxy service port.')
@click.option(
  '--proxy-regular-upstream',
  multiple=True,
  help='Map request host:port to an upstream for regular proxy mode. Form: <HOST>:<PORT>=<SPEC>, where SPEC is "http[s]://host[:port]".',
)
@click.option('--public-dir-path', multiple=True, help='Path to public files. Used for mocking requests in mock and record modes. Can take the form <FOLDER-PATH>[:<ORIGIN>].')
@ConditionalDecorator(lambda f: click.option('--remote-project-key', help='Use remote project for endpoint definitions.')(f), is_local and is_remote)
@click.option('--response-fixtures-path', multiple=True, help='Path to response fixtures yaml. Used for mocking requests in mock and record modes. Can take the form <FILE-PATH>[:<ORIGIN>].')
@click.option('--request-log-enable', is_flag=True, default=False, required=False, help='Enable intercepted requests logging.')
@click.option('--request-log-level', default=logger.INFO, type=click.Choice([logger.DEBUG, logger.INFO, logger.WARNING, logger.ERROR]), help='Log level for intercepted requests.')
@click.option('--request-log-append', is_flag=True, default=False, required=False, help='Append to the intercepted requests log.')
@click.option('--settings-commit', is_flag=True, default=False, help='Commit options to the settings.yml file.')
@click.option('--settings-watch', is_flag=True, default=False, help='Watch and apply changes in the settings.yml file.')
@click.option('--ssl-insecure', is_flag=True, default=False, help='Do not verify upstream server SSL/TLS certificates.')
@click.option('--ui-host', default='0.0.0.0', help='Address to bind UI to.')
@click.option('--ui-port', default=4200, type=click.IntRange(1, 65535), help='UI service port.')
@click.option('--upstream-auth', help='Add HTTP Basic authentication to upstream proxy and reverse proxy requests. Format: username:password')
def run(**kwargs):
    import dotenv

    from .app.proxy.run import run as run_proxy
    from .app.cli.helpers.options import (
      normalize_lifecycle_hooks_path,
      normalize_openapi_specification_path,
      normalize_proxy_regular_upstream,
      normalize_public_dir_path,
      normalize_response_fixtures_path,
    )

    if os.path.exists('.env'):
      dotenv.load_dotenv('.env')

    settings: Settings = Settings.instance()

    if kwargs.get('context_dir_path'):
      os.environ[env_vars.AGENT_CONTEXT_DIR] = kwargs['context_dir_path']

      # Reload settings to be relative to new context directory
      settings = settings.handle_chdir()

    if kwargs.get('settings_watch'):
      # Observe config for changes
      settings.watch()

    if not kwargs.get('ca_certs_dir_path'):
      kwargs['ca_certs_dir_path'] = DataDir.instance().ca_certs_dir_path

    if kwargs.get('headless'):
      os.environ[env_vars.AGENT_HEADLESS] = '1'

    if kwargs.get('intercept'):
      os.environ[env_vars.AGENT_INTERCEPT_ACTIVE] = '1'

    if kwargs.get('intercept_mode'):
      os.environ[env_vars.AGENT_INTERCEPT_MODE] = kwargs['intercept_mode']
      settings.proxy.intercept.mode = kwargs['intercept_mode']

    if kwargs.get('lifecycle_hooks_path'):
      os.environ[env_vars.AGENT_LIFECYCLE_HOOKS_PATH] = normalize_lifecycle_hooks_path(
        kwargs['lifecycle_hooks_path']
      )

    if kwargs.get('openapi_specification_path'):
      os.environ[env_vars.AGENT_OPENAPI_SPECIFICATION_PATH] = normalize_openapi_specification_path(
        kwargs['openapi_specification_path']
      )

    if kwargs.get('proxy_regular_upstream'):
      os.environ[env_vars.AGENT_PROXY_REGULAR_UPSTREAM] = normalize_proxy_regular_upstream(
        kwargs['proxy_regular_upstream']
      )

    if kwargs.get('public_dir_path'):
      # Join multiple paths with commas
      os.environ[env_vars.AGENT_PUBLIC_DIRECTORY_PATH] = normalize_public_dir_path(
        kwargs['public_dir_path']
      )

    if kwargs.get('remote_project_key'):
      os.environ[env_vars.AGENT_REMOTE_PROJECT_KEY] = kwargs['remote_project_key']

    if kwargs.get('response_fixtures_path'):
      os.environ[env_vars.AGENT_RESPONSE_FIXTURES_PATH] = normalize_response_fixtures_path(
        kwargs['response_fixtures_path']
      )

    if not os.getenv(env_vars.LOG_LEVEL):
      os.environ[env_vars.LOG_LEVEL] = kwargs['log_level']

    if kwargs.get('api_url'):
      os.environ[env_vars.API_URL] = kwargs['api_url']

    if not kwargs.get('headless'):
      ui_url = f"http://{kwargs['ui_host']}:{kwargs['ui_port']}"
      os.environ[env_vars.AGENT_UI_URL] = ui_url
      settings.ui.active = True
      settings.ui.url = ui_url
    else:
      settings.ui.active = False

    if not kwargs.get('proxyless'):
      proxy_url = f"http://{kwargs['proxy_host']}:{kwargs['proxy_port']}"
      os.environ[env_vars.AGENT_PROXY_URL] = proxy_url
      settings.proxy.url = proxy_url

    if kwargs.get('request_log_enable'):
      if os.environ.get(WORKFLOW_NAME_ENV):
        from stoobly_agent.lib.intercepted_requests.scaffold_logger import ScaffoldInterceptedRequestsLogger
        RequestLogger = ScaffoldInterceptedRequestsLogger
      else:
        from stoobly_agent.lib.intercepted_requests.simple_logger import SimpleInterceptedRequestsLogger
        RequestLogger = SimpleInterceptedRequestsLogger

      # If not appending, do that first (it handles enable internally)
      if not kwargs.get('request_log_append'):
        RequestLogger.truncate()
      else:
        RequestLogger.enable_logger_file()

      # Set log level after logger is enabled
      request_log_level = kwargs.get('request_log_level')
      if request_log_level:
        RequestLogger.set_log_level(request_log_level)

    if kwargs.get('detached'):
      # Run in detached mode with output redirection
      import subprocess
      
      # Build the command to run in background
      cmd = [sys.executable, '-m', 'stoobly_agent'] + sys.argv[1:]
      # Remove the --detached flag and its value from the command
      detached_index = None
      for i, arg in enumerate(cmd):
        if arg == '--detached':
          detached_index = i
          break
      if detached_index is not None:
        cmd.pop(detached_index)  # Remove --detached
        if detached_index < len(cmd) and not cmd[detached_index].startswith('--'):
          cmd.pop(detached_index)  # Remove the file path
      
      # Start the process in background with output redirection
      with open(kwargs['detached'], 'w') as output_file:
        process = subprocess.Popen(
          cmd,
          stdout=output_file,
          stderr=subprocess.STDOUT,  # Redirect stderr to stdout
          preexec_fn=os.setsid  # Create new process group
        )
      
      print(process.pid)
      return
    else:
      if kwargs.get('settings_commit'):
        settings.commit()

      # Run in foreground mode
      ui_thread = None
      if not kwargs.get('headless'):
        from .app.api import run as run_api
        try:
          ui_thread = run_api(**kwargs)
        except OSError as e:
          click.echo(
            f"UI failed to listen on {kwargs['ui_host']}:{kwargs['ui_port']} with {e}",
            err=True,
          )
          if e.errno == errno.EADDRINUSE:
            click.echo('Choose another UI port with --ui-port.', err=True)
          elif isinstance(e, socket.gaierror) or e.errno == errno.EADDRNOTAVAIL:
            click.echo('Choose another UI host with --ui-host.', err=True)
          click.echo('Error logged during startup, exiting...', err=True)
          sys.exit(1)

      if not kwargs.get('proxyless'):
        log_id = 'Proxy'
        Logger.instance(log_id).info(f"starting with mode {kwargs['proxy_mode']} and listening at {kwargs['proxy_host']}:{kwargs['proxy_port']}")
        Logger.instance(log_id).info(f"{'' if settings.proxy.intercept.active else 'not yet '}configured to {settings.proxy.intercept.mode}")
        run_proxy(**kwargs)
      elif ui_thread:
        # Without a proxy, the UI is the only thing keeping the process alive
        try:
          ui_thread.join()
        except KeyboardInterrupt:
          return
        click.echo('Error logged during startup, exiting...', err=True)
        sys.exit(1)

@main.command(
  help="Mock request"
)
@click.option('-b', '--cookie', multiple=True, help='''
  Pass the data to the HTTP server in the Cookie header. It is supposedly the
  data previously received from the server in a Set-Cookie line. The data should
  be in the format "NAME1=VALUE1; NAME2=VALUE2". If no = sign is used in the
  argument, it is instead treated as a filename to read previously stored cookie from.
''')
@click.option('-d', '--data', default='', help='HTTP POST data')
@click.option('--format', type=click.Choice([RAW_FORMAT]), help='Format response')
@click.option('-H', '--header', multiple=True, help='Pass custom header(s) to server')
@click.option('--lifecycle-hooks-path', help='Path to lifecycle hooks script.')
@click.option(
  '--log-level', default=logger.WARNING, type=click.Choice([logger.DEBUG, logger.INFO, logger.WARNING, logger.ERROR]),
  help=f'''
    Configure which logs to print. Defaults to {logger.WARNING}.
  '''
)
@click.option('--openapi-specification-path', help='Path to OpenAPI specification file.')
@click.option('-o', '--output', help='Write to file instead of stdout')
@ConditionalDecorator(lambda f: click.option('--project-key')(f), is_remote)
@click.option('--public-dir-path', help='Path to public files. Used for mocking requests in mock and record modes.')
@ConditionalDecorator(lambda f: click.option('--remote-project-key', help='Use remote project for endpoint definitions.')(f), is_local and is_remote)
@click.option('--response-fixtures-path', help='Path to response fixtures yaml. Used for mocking requests in mock and record modes.')
@click.option('-X', '--request', default='GET', help='Specify request command to use')
@click.option('--scenario-key')
@click.argument('url')
def mock(**kwargs):
  from stoobly_agent.app.cli.helpers.handle_mock_service import print_raw_response
  from stoobly_agent.app.proxy.constants import custom_response_codes
  from stoobly_agent.lib.utils.decode import decode

  os.environ[env_vars.LOG_LEVEL] = kwargs['log_level']
  
  if kwargs.get('remote_project_key'):
    validate_project_key(kwargs['remote_project_key'])

  response = __replay(mode.MOCK, **kwargs)

  if response.status_code == custom_response_codes.NOT_FOUND:
    content = response.content
    print(f"Error: {decode(content)}")
    sys.exit(1)

  if kwargs['format'] == RAW_FORMAT:
    print_raw_response(response, kwargs['output'])
  else:
    content = response.content

    if not kwargs['output']:
      print(decode(content), end='')
    else:
      with open(kwargs['output'], 'w') as fp:
        fp.write(decode(content)) 

@main.command(
  help="Record request"
)
@click.option('-b', '--cookie', multiple=True, help='''
  Pass the data to the HTTP server in the Cookie header. It is supposedly the
  data previously received from the server in a Set-Cookie line. The data should
  be in the format "NAME1=VALUE1; NAME2=VALUE2". If no = sign is used in the
  argument, it is instead treated as a filename to read previously stored cookie from.
''')
@click.option('-d', '--data', default='', help='HTTP POST data')
@click.option('--format', type=click.Choice([RAW_FORMAT]), help='Format response')
@click.option('-H', '--header', multiple=True, help='Pass custom header(s) to server')
@click.option('--lifecycle-hooks-path', help='Path to lifecycle hooks script.')
@click.option('-o', '--output', help='Write to file instead of stdout')
@ConditionalDecorator(lambda f: click.option('--project-key')(f), is_remote)
@click.option('-X', '--request', default='GET', help='Specify request command to use')
@click.option('--scenario-key')
@click.argument('url')
def record(**kwargs):
  from stoobly_agent.app.cli.helpers.handle_mock_service import print_raw_response

  response = __replay(mode.RECORD, **kwargs) 

  if kwargs['format'] == RAW_FORMAT:
    print_raw_response(response, kwargs['output'])
  else:
    content: bytes = response.raw.data

    if not kwargs['output']:
      try:
        print(content.decode(json.detect_encoding(content)), end='')
      except UnicodeDecodeError:
        print('Warning: Binary output can mess up your terminal.')
    else:
      with open(kwargs['output'], 'w') as fp:
        fp.write(content.decode(json.detect_encoding(content))) 

@main.command(
  help="Test request"
)
@click.option('-b', '--cookie', multiple=True, help='''
  Pass the data to the HTTP server in the Cookie header. It is supposedly the
  data previously received from the server in a Set-Cookie line. The data should
  be in the format "NAME1=VALUE1; NAME2=VALUE2". If no = sign is used in the
  argument, it is instead treated as a filename to read previously stored cookie from.
''')
@click.option('-d', '--data', default='', help='HTTP POST data')
@click.option('--filter', default=test_filter.ALL, type=click.Choice([test_filter.ALL, test_filter.ALIAS, test_filter.LINK]), help='For iterable responses, selectively test properties.')
@click.option('--format', type=click.Choice([BODY_FORMAT, JSON_FORMAT]), help='Format test output.')
@click.option('-H', '--header', multiple=True, help='Pass custom header(s) to server')
@click.option('--lifecycle-hooks-path', help='Path to lifecycle hooks script.')
@click.option(
  '--log-level', default=logger.WARNING, type=click.Choice([logger.DEBUG, logger.INFO, logger.WARNING, logger.ERROR]),
  help=f'''
    Configure which logs to print. Defaults to {logger.WARNING}.
  '''
)
@click.option('--openapi-specification-path', help='Path to OpenAPI specification file.')
@click.option(
  '--output-level', default=test_output_level.PASSED, type=click.Choice([test_output_level.FAILED, test_output_level.SKIPPED, test_output_level.PASSED]),
  help=f'''
    Configure which tests to print. Defaults to {test_output_level.PASSED}.
  '''
)
@ConditionalDecorator(lambda f: click.option('--project-key')(f), is_remote)
@click.option('--public-dir-path', help='Path to public files. Used for mocking requests in mock and record modes.')
@ConditionalDecorator(lambda f: click.option('--remote-project-key', help='Use remote project for endpoint definitions.')(f), is_local and is_remote)
@ConditionalDecorator(lambda f: click.option('--report-key', help='Save to report.')(f), is_remote)
@click.option('--response-fixtures-path', help='Path to response fixtures yaml. Used for mocking requests in mock and record modes.')
@click.option('-X', '--request', default='GET', help='Specify request command to use')
@ConditionalDecorator(lambda f: click.option('--save', is_flag=True, default=False, help='Saves test results.')(f), is_remote)
@click.option('--scenario-key')
@click.option('--strategy', default=test_strategy.DIFF, type=click.Choice([test_strategy.CONTRACT, test_strategy.CUSTOM, test_strategy.DIFF, test_strategy.FUZZY]), help='How to test responses.')
@click.argument('url')
def test(**kwargs):
  from stoobly_agent.app.cli.helpers.handle_test_service import (
    SessionContext,
    exit_on_failure,
    handle_test_complete,
    handle_test_session_complete,
  )
  from stoobly_agent.app.cli.helpers.test_facade import TestFacade
  from stoobly_agent.lib.api.keys.project_key import InvalidProjectKey, ProjectKey

  os.environ[env_vars.LOG_LEVEL] = kwargs['log_level']

  if kwargs.get('remote_project_key'):
    validate_project_key(kwargs['remote_project_key'])

  if kwargs.get('report_key'):
    if not kwargs.get('save'):
      print("Error: Missing --save option", file=sys.stderr)
      sys.exit(1)
    validate_report_key(kwargs['report_key'])

  project_id = -1
  try:
    project_id = ProjectKey(settings.proxy.intercept.project_key).id
  except InvalidProjectKey:
    pass

  session_context: SessionContext = {
    'aggregate_failures': False,
    'passed': 0,
    'project_id': project_id,
    'skipped': 0,
    'test_facade': TestFacade(settings),
    'total': 0,
  }

  kwargs['after_replay'] = lambda context: handle_test_complete(
    context, session_context, format=kwargs.get('format'), output_level=kwargs.get('output_level')
  )
  kwargs['test_filter'] = kwargs.pop('filter', test_filter.ALL)
  kwargs['test_strategy'] = kwargs.pop('strategy', test_strategy.DIFF)
  kwargs['test_save_results'] = kwargs.pop('save', False)

  __replay(mode.TEST, **kwargs)

  handle_test_session_complete(session_context, format=kwargs.get('format'))
  exit_on_failure(session_context, format=kwargs.get('format'))

def __build_request_from_curl(**kwargs):
  import requests

  from stoobly_agent.app.cli.helpers.cookie_header import build_cookie_header
  
  headers = {}
  for header in kwargs['header']:
    toks = header.split(':', 1)

    if len(toks) != 2:
      continue

    headers[toks[0].strip()] = toks[1].strip()

  cookie_header = build_cookie_header(kwargs.get('cookie') or (), kwargs['url'])
  if cookie_header:
    existing_key = next((key for key in headers if key.lower() == 'cookie'), None)
    if existing_key:
      headers[existing_key] = f"{headers[existing_key]}; {cookie_header}"
    else:
      headers['Cookie'] = cookie_header

  return requests.Request(
    data=kwargs['data'],
    headers=headers,
    method=kwargs['request'],
    url=kwargs['url']
  )

def __replay(mode, **kwargs):
  from stoobly_agent.app.cli.helpers.context import ReplayContext
  from stoobly_agent.app.proxy.replay.replay_request_service import replay as replay_request
  
  if kwargs.get('scenario_key'):
    validate_scenario_key(kwargs['scenario_key'])

  request = __build_request_from_curl(**kwargs)

  context = ReplayContext.from_python_request(request)
  return replay_request(context, {
    **kwargs,
    'mode': mode,
  })