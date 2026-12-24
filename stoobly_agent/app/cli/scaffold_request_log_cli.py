import click

from stoobly_agent.app.cli.helpers.log_options import build_log_filters, log_list_options
from stoobly_agent.app.cli.helpers.print_service import FORMATS
from stoobly_agent.app.cli.scaffold.cli_app import app_from_kwargs, validate_app
from stoobly_agent.app.cli.scaffold.workflow_namespace import WorkflowNamespace
from stoobly_agent.lib.intercepted_requests.scaffold_logger import ScaffoldInterceptedRequestsLogger

@click.group(
  epilog="Run 'stoobly-agent scaffold request COMMAND --help' for more information on a command.",
  help="Manage scaffold requests"
)
@click.pass_context
def request(ctx):
    pass


@click.group(
  epilog="Run 'stoobly-agent scaffold request log COMMAND --help' for more information on a command.",
  help="Manage intercepted requests logs for workflows"
)
@click.pass_context
def request_log(ctx):
    pass

@request_log.command(name="describe", help="Describe intercepted requests log")
@click.option('--app-dir-path', default=None, help='Path to application directory.')
@click.option('--format', type=click.Choice(FORMATS), help='Format output.')
@click.option('--namespace', help='Workflow namespace to get logs for.')
@click.argument('workflow_name')
def request_log_describe(**kwargs):
    app = app_from_kwargs(kwargs)
    validate_app(app, require_context=False)
    workflow_namespace = WorkflowNamespace(app, kwargs.get('namespace') or kwargs.get('workflow_name'), mkdir=False)

    ScaffoldInterceptedRequestsLogger.get_log_file_path(
        workflow=kwargs.get('workflow_name'),
        namespace=kwargs.get('namespace'),
        workflow_namespace=workflow_namespace,
        output_format=kwargs.get('format'),
    )

@request_log.command(name="list", help="List intercepted requests log entries")
@click.option('--app-dir-path', default=None, help='Path to application directory.')
@click.option('--namespace', help='Workflow namespace to list logs for.')
@click.option('--service-name', default=None, help='Filter by service name.')
@log_list_options
@click.argument('workflow_name')
def request_log_list(**kwargs):
    app = app_from_kwargs(kwargs)
    validate_app(app, require_context=False)
    workflow_namespace = WorkflowNamespace(app, kwargs.get('namespace') or kwargs.get('workflow_name'), mkdir=False)
    filters = build_log_filters(kwargs, extra_keys=['service_name'])

    ScaffoldInterceptedRequestsLogger.dump_logs(
        workflow=kwargs.get('workflow_name'),
        namespace=kwargs.get('namespace'),
        workflow_namespace=workflow_namespace,
        filters=filters if filters else None,
        output_format=kwargs.get('format'),
        select=kwargs.get('select'),
        without_headers=kwargs.get('without_headers', False),
        follow=kwargs.get('follow', False),
    )

@request_log.command(name="truncate", help="Truncate intercepted requests log entries")
@click.option('--app-dir-path', default=None, help='Path to application directory.')
@click.option('--namespace', help='Workflow namespace to truncate logs for.')
@click.argument('workflow_name')
def request_log_truncate(**kwargs):
    app = app_from_kwargs(kwargs)
    validate_app(app, require_context=False)
    workflow_namespace = WorkflowNamespace(app, kwargs.get('namespace') or kwargs.get('workflow_name'))
    
    ScaffoldInterceptedRequestsLogger.truncate(
        workflow=kwargs.get('workflow_name'),
        namespace=kwargs.get('namespace'),
        workflow_namespace=workflow_namespace,
    )

request.add_command(request_log, name="log")
