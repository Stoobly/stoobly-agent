import os
import pdb
import shlex
import signal
import subprocess
import sys
import time

from types import FunctionType
from typing import Optional, List

from stoobly_agent.app.cli.scaffold.templates.constants import CORE_BUILD_SERVICE_NAME, CORE_ENTRYPOINT_SERVICE_NAME, CUSTOM_INIT, CUSTOM_RUN, MAINTAINED_INIT, MAINTAINED_RUN
from stoobly_agent.app.cli.scaffold.workflow_run_command import WorkflowRunCommand
from stoobly_agent.app.cli.types.workflow_run_command import WorkflowUpOptions, WorkflowDownOptions, WorkflowLogsOptions
from stoobly_agent.app.cli.scaffold.run import iter_commands, run_options
from stoobly_agent.config.constants.env_vars import APP_DIR as STOOBLY_APP_DIR, CONTEXT_DIR as STOOBLY_CONTEXT_DIR
from stoobly_agent.config.data_dir import DATA_DIR_NAME
from stoobly_agent.lib.logger import Logger
from stoobly_agent.lib.utils.port import is_port_listening

LOG_ID = 'LocalWorkflowRunCommand'

# How long to wait for a detached workflow to bind its ports before assuming it is up
STARTUP_TIMEOUT = 30
STARTUP_POLL_INTERVAL = 0.25

# How long to wait after SIGTERM, then after SIGKILL, when stopping a workflow process
STOP_GRACE_PERIOD = 2
STOP_KILL_WAIT = 1

class LocalWorkflowRunCommand(WorkflowRunCommand):
  """Local workflow run command that executes stoobly-agent run directly."""

  def __init__(self, app, services=None, script=None, **kwargs):
    if not kwargs.get('service_name'):
      kwargs['service_name'] = CORE_ENTRYPOINT_SERVICE_NAME

    super().__init__(app, **kwargs)
    
    self.services = services or []
    self.script = script

    self._log_file_path = None
    self._pid_file_path = None

  @property
  def log_file_path(self):
    """Get the path to the PID file for this workflow."""
    if not self._log_file_path:
      self._log_file_path = self.workflow_namespace.log_file_path(self.workflow_name)
    return self._log_file_path

  @property
  def pid_file_extension(self):
    return self.workflow_namespace.pid_file_extension

  @property
  def pid_file_path(self):
    """Get the path to the PID file for this workflow."""
    if not self._pid_file_path:
      self._pid_file_path = self.workflow_namespace.pid_file_path(self.workflow_name)
    return self._pid_file_path

  def _read_pid(self, file_path = None) -> Optional[int]:
    """Read the process PID from the PID file."""
    file_path = file_path or self.pid_file_path
    if not os.path.exists(file_path):
      return None
    
    try:
      with open(file_path, 'r') as f:
        return int(f.read().strip())
    except (ValueError, IOError):
      return None

  def _kill_process(self, pid: int, signal_type=signal.SIGTERM):
    """Kill a process by PID."""
    try:
      os.kill(pid, signal_type)
      return True
    except (OSError, ProcessLookupError):
      return False

  def _stop_process(self, pid: int) -> bool:
    """Stop a process with SIGTERM, escalating to SIGKILL. Returns True if it stopped."""
    logger = Logger.instance(LOG_ID)

    # Try graceful shutdown first with SIGTERM
    logger.info(f"Sending SIGTERM to process {pid} for {self.workflow_name}")
    self._kill_process(pid, signal.SIGTERM)
    time.sleep(STOP_GRACE_PERIOD)

    if self._is_process_running(pid):
      logger.info(f"Process {pid} still running, sending SIGKILL")
      self._kill_process(pid, signal.SIGKILL)
      time.sleep(STOP_KILL_WAIT)

      if self._is_process_running(pid):
        logger.warning(f"Process {pid} may still be running after SIGKILL")
        return False

    logger.info(f"Successfully stopped process {pid} for {self.workflow_name}")
    return True

  def _is_process_running(self, pid: int) -> bool:
    """Check if a process is still running."""
    try:
      os.kill(pid, 0)  # Signal 0 doesn't kill the process, just checks if it exists
      return True
    except (OSError, ProcessLookupError):
      return False

  def exec_service_script(self, step_script_path: str, args: List[str], cwd = None, env = None):
    workflow_path = cwd or self.workflow_path

    # Change directory to workflow path
    command = [step_script_path] + args
    if self.script:
      command = [f"cd \"{workflow_path}\";"] + command

    # Write the command to self.script_path
    if self.script:
      print(' '.join(command), file=self.script)

    if self.dry_run:
      print(' '.join(command))
    else:
      result = self.exec_command(['sh', '-c', ' '.join(command)], cwd=workflow_path)  
      if result.returncode != 0:
        sys.exit(1)

  def exec_command(self, command: List[str], **kwargs):
    options = kwargs.copy()
    if 'env' in options:
      del options['env']

    # Shell env wins over workflow .env
    env = self.merge_dotenv(self.workflow_dotenv_path)

    # Ensure the context directory is set
    env[STOOBLY_APP_DIR] = self.app_dir_path
    env[STOOBLY_CONTEXT_DIR] = self.context_dir_path

    if kwargs.get('env') is not None:
      env.update(kwargs.get('env'))

    return subprocess.run(command, env=env, **options)

  def service_up(self, **options: WorkflowUpOptions):
    print_service_header = options.get('print_service_header')
    service_name = self.service_name
    workflow_template = self.workflow_template

    if print_service_header:
      print_service_header(service_name)

    self.write_env(**options)

    # If service is build or entrypoint, use path in templates/build/services/SERVICE_NAME/.init
    if service_name in [CORE_BUILD_SERVICE_NAME, CORE_ENTRYPOINT_SERVICE_NAME]:
      init_script_path = os.path.join(self.service_templates_root_dir, service_name, workflow_template, MAINTAINED_INIT)
      run_script_path = os.path.join(self.workflow_path, MAINTAINED_RUN)
      
      if not os.path.exists(run_script_path):
        run_script_path = os.path.join(self.service_templates_root_dir, service_name, workflow_template, MAINTAINED_RUN)
    else:
      # Absolute path to workflow .init script
      # e.g. stoobly_agent/app/cli/scaffold/templates/build/workflows/record/.init
      init_script_path = os.path.join(self.workflow_templates_build_dir, MAINTAINED_INIT)

      run_script_path = os.path.join(self.workflow_templates_build_dir, MAINTAINED_RUN)

    self.exec_service_script(init_script_path, [CUSTOM_INIT])

    # Run script is the entrypoint, run in current working directory
    entrypoint_path = os.path.join(DATA_DIR_NAME, self.workflow_relative_path, CUSTOM_RUN)
    self.exec_service_script(run_script_path, [entrypoint_path], cwd=os.getcwd())

  def up(self, **options: WorkflowUpOptions):
    """Start the workflow using local stoobly-agent run."""

    if not self.dry_run:
      self.__iterate_active_workflows(handle_active=self.__handle_up_active, handle_stale=self.__handle_up_stale)
      self.context_lock.access()

    # iterate through each service in the workflow
    commands = self.workflow_service_commands(**options)
   
    def on_service_up(command):
      command.service_up(**options)

    def on_before_entrypoint(
      lifecycle_hooks_paths,
      openapi_specification_paths,
      proxy_regular_upstreams,
      public_directory_paths, 
      response_fixtures_paths, 
    ):
      self.__up_command(
        lifecycle_hooks_paths,
        openapi_specification_paths,
        proxy_regular_upstreams,
        public_directory_paths, 
        response_fixtures_paths,
        **options
      )

    iter_commands(
      commands,
      handle_command=on_service_up,
      handle_before_entrypoint=on_before_entrypoint,
    )

  def down(self, **options: WorkflowDownOptions):
    """Stop the workflow by killing the local process."""

    # Intentially run this during dry run, we need the PID to be returned
    pid = self.__find_and_verify_workflow_pid()
    if not pid:
      return
    
    # Kill the process
    if self.script:
      self.__dry_run_down(pid, self.script)

    if self.dry_run:
      self.__dry_run_down(pid, sys.stdout)
    else:
      try:
        self._stop_process(pid)
        self.__release()  
      except Exception as e:
        Logger.instance(LOG_ID).error(f"Failed to stop {self.workflow_name}: {e}")

    if not options.get('skip_denormalize_down') and self.app.is_denormalized(self.workflow_namespace):
      self.app.denormalize_down(
        self.workflow_namespace,
        dry_run=self.dry_run,
        script=self.script if self.script else sys.stdout
      )
      
  def logs(self, **options: WorkflowLogsOptions):
    """Show logs for the local workflow process."""
    follow = options.get('follow', False)
    tail = options.get('tail')

    if not self.dry_run:
      self.__find_and_verify_workflow_pid()
    
    # Build log command
    log_file = f"{self.log_file_path}"
    if self.script:
      self.__dry_run_logs(log_file, self.script, follow, tail)

    if self.dry_run:
      self.__dry_run_logs(log_file, sys.stdout, follow, tail)
    else:
      try:
        subprocess.run(self.__build_log_command(log_file, follow, tail))
      except subprocess.CalledProcessError as e:
        Logger.instance(LOG_ID).error(f"Failed to show logs for {self.workflow_name}: {e}")

  def workflow_service_commands(self, **options: WorkflowUpOptions):
    commands = list(map(lambda service_name: LocalWorkflowRunCommand(self.app, service_name=service_name, **options), self.services))
    commands.sort(key=lambda command: command.service_config.priority)
    return commands

  def __create_pid_file(self, pid: int):
    """Write the process PID to the PID file."""
    os.makedirs(os.path.dirname(self.pid_file_path), exist_ok=True)
    with open(self.pid_file_path, 'w') as f:
      f.write(str(pid))

  def __dry_run_down(self, pid: int, output_file: str):
    print(f"# Stop {self.workflow_name} (PID: {pid})", file=output_file)
    print(f"kill {pid} || true", file=output_file)
    print("sleep 1", file=output_file)
    print(f"kill -0 {pid} 2>/dev/null && kill {pid} || true", file=output_file)
    print(f"rm -f {shlex.quote(self.pid_file_path)}", file=output_file)

  def __build_log_command(
    self, log_file: str, follow: bool, tail: Optional[int]
  ) -> List[str]:
    """Build the command that shows the workflow log file.

    Args:
      log_file: Path to the workflow log file.
      follow: Whether to keep streaming new lines.
      tail: Number of lines to show from the end of the log, None for no limit.

    Returns:
      The command as a list of arguments.
    """
    if not follow and tail is None:
      return ['cat', log_file]

    command = ['tail']
    if tail is not None:
      command.extend(['-n', str(tail)])
    if follow:
      command.append('-f')
    command.append(log_file)
    return command

  def __dry_run_logs(
    self, log_file: str, output_file: str, follow: bool, tail: Optional[int]
  ):
    print(f"# Show logs for {self.workflow_name}", file=output_file)
    print(' '.join(self.__build_log_command(log_file, follow, tail)), file=output_file)

  def __find_and_verify_workflow_pid(self):
    # Find and verify the workflow PID
    pid = self._read_pid()

    if not pid:
      Logger.instance(LOG_ID).error(f"Workflow {self.workflow_name} is not running.")

      # If the workflow name does not match the workflow namespace, then recommend with --namespace option
      if self.workflow_name != self.workflow_namespace.namespace:
        Logger.instance(LOG_ID).error(f"Run `stoobly-agent scaffold workflow up {self.workflow_name} --namespace {self.workflow_namespace.namespace}` to start it first.")
      else:
        Logger.instance(LOG_ID).error(f"Run `stoobly-agent scaffold workflow up {self.workflow_name}` to start it first.")

      sys.exit(1)
    
    if not self._is_process_running(pid):
      Logger.instance(LOG_ID).info(f"Process {pid} for {self.workflow_name} is not running")
      if not self.dry_run:
        self.__release()
      return None

    return pid

  def __handle_up_active(self, folder: str, pid: str, pid_file_path: str):
    # Allow re-running the same workflow, bring workflow down first
    if pid_file_path == self.pid_file_path and os.path.exists(pid_file_path):
      # Important: At this point, the app has already been denormalized.
      # Skip denormalize.down so the copy remains for this re-run.
      self.down(skip_denormalize_down=True)
    else:
      file_name = os.path.basename(pid_file_path)
      workflow_name = self.workflow_name

      # If the folder is not the same as the workflow name, then the workflow is namespaced, get the real workflow name
      if folder != self.workflow_name:
        workflow_name = file_name.split(self.pid_file_extension)[0]

      # If the workflow is namespaced, allow it to run at the same time
      # Same workflow with same namespace is covered by pid_file_path check
      if workflow_name == self.workflow_name:
        return

      Logger.instance(LOG_ID).error(f"Workflow {workflow_name} is already running with PID {pid}")

      if folder != workflow_name:
        Logger.instance(LOG_ID).error(f"Run `stoobly-agent scaffold workflow down {workflow_name} --namespace {folder}` to stop it first.")
      else:
        Logger.instance(LOG_ID).error(f"Run `stoobly-agent scaffold workflow down {workflow_name}` to stop it first.")

      sys.exit(1)

  def __handle_up_stale(self, folder: str, pid: str, pid_file_path: str):
    # PID file exists but process is not running, clean it up
    os.remove(pid_file_path)

  def __iterate_active_workflows(self, **kwargs):
    handle_active: FunctionType = kwargs.get('handle_active')
    handle_stale: FunctionType = kwargs.get('handle_stale')
    tmp_dir_path = self.app.app_data_dir.tmp_dir_path

    # For each folder in self.app.app_data_dir.tmp_dir_path
    for folder in os.listdir(tmp_dir_path):
      folder_path = os.path.join(tmp_dir_path, folder)

      # If the folder is not a directory, skip
      if not os.path.isdir(folder_path):
        continue

      # For each file in folder_path that ends with .pid
      for file in os.listdir(folder_path):
        if not file.endswith(self.pid_file_extension):
          continue
          
        # If the folder contains a .pid file, then another workflow is running
        pid_file_path = os.path.join(folder_path, file)
        pid = self._read_pid(pid_file_path)
        if pid and self._is_process_running(pid):
          if handle_active:
            handle_active(folder, pid, pid_file_path)
        else:
          if handle_stale:
            handle_stale(folder, pid, pid_file_path)

  def __up_command(self,
    lifecycle_hooks_paths: List[str],
    openapi_specification_paths: List[str],
    proxy_regular_upstreams: List[str],
    public_directory_paths: List[str],
    response_fixtures_paths: List[str],
    **options: WorkflowUpOptions
  ):
    # Write .env before starting proxy so it can load WORKFLOW_NAME, etc.
    self.write_env(**options)

    # Build the stoobly-agent run command
    command = ['stoobly-agent', 'run']
    # Uncomment the following line for local development
    #command = ['poetry', '-C', '<PATH-TO-STOOBLY-AGENT-REPO>', 'run', 'stoobly-agent', 'run']

    # Use the log file path as the detached output file
    command.extend(['--detached', self.log_file_path])

    # Use the context dir path as the request log context dir path
    command.extend(['--context-dir-path', self.app.context_dir_path])

    options = run_options(
      self.app_config,
      log_level=options.get('log_level'),
      lifecycle_hooks_paths=lifecycle_hooks_paths,
      openapi_specification_paths=openapi_specification_paths,
      proxy_regular_upstreams=proxy_regular_upstreams,
      public_directory_paths=public_directory_paths,
      response_fixtures_paths=response_fixtures_paths,
    )

    command.extend(options)

    # Convert command to string
    command_str = ' '.join(command)

    # Run in background using the main run command's --detached option
    if self.script:
      # Write to script for detached execution
      script_lines = [
        f"# Start {self.workflow_name} in background using --detached",
        f"{command_str} > {self.pid_file_path}",
        f"echo \"Started {self.workflow_name} with PID: $(cat {self.pid_file_path})\""
      ]
      for line in script_lines:
        print(line, file=self.script)

    if self.dry_run or self.app.containerized:
      print(command_str)
    else:
      self.__validate_ports_available()

      # Execute directly
      try:
        # Run the command within workflow path
        result = self.exec_command(
          command,
          capture_output=True,
          text=True,
          cwd=self.workflow_path,
        )

        if result.returncode != 0:
          self.__handle_up_error()

        # The --detached option prints the PID to stdout
        pid = int(result.stdout.strip())

        # The detached process can fail after it is spawned, e.g. when a port is taken
        if not self.__wait_for_startup(pid):
          self.__handle_up_error()

        # Write PID to file
        self.__create_pid_file(pid)

        Logger.instance(LOG_ID).info(f"Started {self.workflow_name} with PID: {pid}")
      except subprocess.CalledProcessError as e:
        self.__handle_up_error()
      except ValueError as e:
        Logger.instance(LOG_ID).error(f"Failed to parse PID from output: {e}")
        self.__handle_up_error()

  def __validate_ports_available(self):
    ports = [('Proxy', self.app_config.proxy_port), ('UI', self.app_config.ui_port)]
    in_use = [(label, port) for label, port in ports if is_port_listening(int(port))]
    if not in_use:
      return

    logger = Logger.instance(LOG_ID)
    for label, port in in_use:
      logger.error(f"{label} port {port} is already in use, cannot start {self.workflow_name}")

    active = []
    def collect_active(folder: str, pid: int, pid_file_path: str):
      if pid_file_path != self.pid_file_path:
        workflow_name = os.path.basename(pid_file_path).split(self.pid_file_extension)[0]
        active.append((workflow_name, folder, pid))
    self.__iterate_active_workflows(handle_active=collect_active)

    for workflow_name, namespace, pid in active:
      logger.error(f"Workflow {workflow_name} (namespace {namespace}) is running with PID {pid} and may be using it")

    logger.error(f"Stop the process using the port, or {self.__change_ports_hint()}")

    self.__release()
    sys.exit(1)

  def __change_ports_hint(self) -> str:
    elsewhere = os.getcwd() != self.app.dir_path
    scaffold_file_path = self.app.app_data_dir.scaffold_file_path
    if os.path.exists(scaffold_file_path):
      path_arg = f" {shlex.quote(scaffold_file_path)}" if elsewhere else ''
      return f"change proxy_port/ui_port in {scaffold_file_path} and run `stoobly-agent scaffold apply{path_arg}`"

    # Apps created with --apply or before scaffold.yml existed have none: app create writes it
    cd_prefix = f"cd {shlex.quote(self.app.dir_path)} && " if elsewhere else ''
    app_name = shlex.quote(self.app_config.name or '<app-name>')
    return (
      f"run `{cd_prefix}stoobly-agent scaffold app create --proxy-port <port> --ui-port <port> {app_name}"
      " && stoobly-agent scaffold apply`"
    )

  def __wait_for_startup(self, pid: int) -> bool:
    """
    Wait until the process listens on its proxy and UI ports.
    Returns False if the process exits first, or is stopped after not listening within STARTUP_TIMEOUT.
    """
    logger = Logger.instance(LOG_ID)
    ports = [int(self.app_config.proxy_port), int(self.app_config.ui_port)]
    deadline = time.monotonic() + STARTUP_TIMEOUT
    while True:
      if not self._is_process_running(pid):
        logger.error(f"Workflow {self.workflow_name} exited during startup (PID: {pid})")
        return False

      if all(is_port_listening(port) for port in ports):
        return True

      if time.monotonic() >= deadline:
        logger.error(f"Workflow {self.workflow_name} (PID: {pid}) did not listen on ports {ports} within {STARTUP_TIMEOUT}s, stopping it")
        self._stop_process(pid)
        return False

      time.sleep(STARTUP_POLL_INTERVAL)

  def __handle_up_error(self):
    if not self.dry_run:
      self.__release()

    log_file = f"{self.log_file_path}"
    # Read log file it exists and print to stderr
    if os.path.exists(log_file):
      with open(log_file, 'r') as f:
        print(f.read(), file=sys.stderr)
    sys.exit(1)

  def __release(self):
    self.workflow_namespace.remove_pid_file(self.workflow_name)
    self.context_lock.release()