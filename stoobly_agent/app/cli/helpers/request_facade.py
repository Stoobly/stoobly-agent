import pdb
from pathlib import Path

from stoobly_agent.app.cli.helpers.replay_facade import ReplayCliOptions, ReplayFacade, TestCliOptions
from stoobly_agent.app.cli.helpers.iterate_group_by import iterate_group_by
from stoobly_agent.app.models.adapters.orm import JoinedRequestStringAdapter
from stoobly_agent.app.models.helpers.create_request_service import InvalidRequestFormatError
from stoobly_agent.app.models.importers import GOR_FORMAT, get_importer
from stoobly_agent.app.models.request_model import RequestModel
from stoobly_agent.app.models.schemas.request import Request
from stoobly_agent.app.cli.helpers.context import ReplayContext
from stoobly_agent.app.proxy.replay.replay_request_service import ReplayRequestOptions, replay, replay_with_trace
from stoobly_agent.app.proxy.replay.trace_context import TraceContext
from stoobly_agent.app.settings import Settings
from stoobly_agent.config.constants import mode
from stoobly_agent.lib.api.keys import ProjectKey, RequestKey
from stoobly_agent.lib.api.keys.scenario_key import ScenarioKey
from stoobly_agent.lib.orm.request import Request as OrmRequest

class RequestNotFoundError(Exception):
  pass

class RequestFacade(ReplayFacade):

  def __init__(self, settings: Settings):
    self.__model = RequestModel(settings)
    self.__settings = settings

    super().__init__(settings)

  def import_file(self, file_path: str, format: str, scenario_key: str = None):
    raw = Path(file_path).read_bytes()
    scenario_id = ScenarioKey(scenario_key).id if scenario_key else None

    importer = get_importer(format)
    try:
      return importer.import_file(raw, scenario_id, settings=self.__settings)
    except InvalidRequestFormatError as e:
      return {'error': str(e)}, 400

  def export(self, request_key: str, format: str = GOR_FORMAT):
    key = RequestKey(request_key)
    request = OrmRequest.find_by(uuid=key.id)

    if not request or request.is_deleted:
      return None, 404

    if not request.response:
      return {'error': 'Request has no response'}, 400

    if format == GOR_FORMAT:
      return JoinedRequestStringAdapter(request).adapt(), 200

    return {'error': 'Invalid format'}, 400

  def create(self, params: dict):
    from stoobly_agent.app.models.factories.resource.local_db.helpers.request_builder import RequestBuilder

    builder_params = {
      'method': params.get('method') or 'GET',
      'url': params['url'],
      'request_body': params.get('body') if params.get('body') is not None else b'',
      'request_headers': params.get('headers') or {},
      'response_body': params.get('response_body') if params.get('response_body') is not None else b'',
      'response_headers': params.get('response_headers') or {},
      'status_code': params.get('status') if params.get('status') is not None else 200,
    }

    if params.get('scenario_id') is not None:
      builder_params['scenario_id'] = params['scenario_id']

    res, status = RequestBuilder(**builder_params).with_settings(self.__settings).build()
    if status != 200:
      return res, status

    created = res['list'][0]
    latency = params.get('latency')
    if latency is None:
      return created, status

    return self.update(created['key'], {'latency': latency})

  def delete(self, request_key: str, **params):
    key = RequestKey(request_key)

    return self.__model.destroy(key.id, **params)

  def update(self, request_key: str, params: dict):
    key = RequestKey(request_key)

    return self.__model.update(key.id, **params)

  def show(self, request_key: str, cli_options: dict):
    key = RequestKey(request_key)

    return self.__model.show(key.id, **{ 
      'project_id': key.project_id, 
      **cli_options 
    })

  def snapshot(self, request_key: str, cli_options: dict):
    key = RequestKey(request_key)

    return self.__model.snapshot(key.id, **cli_options)

  def index(self, project_key, cli_options: dict):
    query_params = { **cli_options }

    if project_key:
      key = ProjectKey(project_key)
      query_params['project_id'] = key.id

    if cli_options.get('scenario_key'):
      key = ScenarioKey(cli_options['scenario_key'])
      query_params['scenario_id'] = key.id
    
    return self.__model.index(**query_params)

  def replay(self, request_key: str, cli_options: ReplayCliOptions):
    replay_context = self.__build_replay_context(request_key)
    # Because record mode also applies replay rules, if record option is set,
    # Use record mode instead of replay mode
    replay_options = {
      'mode': mode.RECORD if cli_options.get('record') else mode.DEVELOP,
      **self.__common_replay_options(request_key),
      **self.common_replay_cli_options(cli_options)
    }

    trace_context = replay_options.get('trace_context')

    return self.__replay(replay_context, trace_context, replay_options)

  def mock(self, request_key: str, cli_options: ReplayCliOptions):
    replay_context = self.__build_replay_context(request_key)
    replay_options = {
      **cli_options,
      **self.__common_replay_options(request_key),
      'mode': mode.MOCK,
    }
    return self.__replay(replay_context, None, replay_options)

  def test(self, request_key: str, cli_options: TestCliOptions):
    replay_context = self.__build_replay_context(request_key)
    replay_options = {
      'mode': mode.TEST,
      'report_key': cli_options.get('report_key'),
      **self.__common_replay_options(request_key),
      **self.common_test_cli_options(cli_options)
    }
    trace_context = replay_options.get('trace_context')

    return self.__replay(replay_context, trace_context, replay_options)

  def __common_replay_options(self, request_key: str):
    return {
      'project_key': ProjectKey.encode(RequestKey(request_key).project_id), # When replaying a specific request, we don't want active project to be used
      'scenario_key': '', # When replaying a specific request, we don't want active scenario to be used
    }

  def __build_replay_context(self, request_key: str):
    request_response, status = self.show(request_key, {
      'body': True,
      'headers': True,
      'query_params': True,
      'response': True,
    })
    if status != 200:
      message = "Request not found" if status == 404 else request_response
      raise RequestNotFoundError(message)
    return ReplayContext(Request(request_response))

  def __replay(self, replay_context: ReplayContext, trace_context: TraceContext, replay_options: ReplayRequestOptions):
    if not trace_context:
      return replay(replay_context, replay_options)

    group_by = replay_options.get('group_by')
    if not group_by:
      trace_context = replay_options['trace_context']
      return replay_with_trace(replay_context, trace_context, replay_options)
    else:
      return iterate_group_by(
        group_by, 
        trace_context,
        lambda trace_context: replay_with_trace(replay_context.clone(), trace_context, replay_options)
      )