import asyncio
import os
import pdb
import threading

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from mitmproxy.http import HTTPFlow as MitmproxyHTTPFlow
    from mitmproxy.http import Request as MitmproxyRequest

from stoobly_agent.app.proxy.handle_develop_service import handle_request_develop, handle_response_develop
from stoobly_agent.app.proxy.handle_mock_service import handle_mock_success, handle_response_mock
from stoobly_agent.app.proxy.utils.request_transformation_entry_logger import RequestTransformationEntryLogger
from stoobly_agent.app.settings.constants.mode import TEST
from stoobly_agent.app.models.request_model import RequestModel
from stoobly_agent.app.proxy.intercept_settings import InterceptSettings
from stoobly_agent.config.constants.env_vars import ENV
from stoobly_agent.config.constants import custom_headers, lifecycle_hooks, mode, record_order, record_policy, record_strategy
from stoobly_agent.lib.intercepted_requests.logger import InterceptedRequestsLogger
from stoobly_agent.lib.logger import Logger

from .constants import custom_response_codes
from .mock.context import MockContext
from .mock.eval_fixtures_service import eval_fixtures
from .mock.eval_request_service import inject_eval_request
from .record.context import RecordContext
from .record.overwrite_scenario_service import overwrite_scenario, overwrite_scenario_with_lock
from .record.upload_request_service import inject_upload_request
from .replay.context import ReplayContext
from .record.sse_record_service import (
    SSE_RESPONSE_ID_KEY,
    finalize_sse_record,
    is_sse_flow,
    start_sse_record,
)
from .replay.body_parser_service import is_event_stream, is_json, is_protobuf, is_xml
from .utils.allowed_request_service import get_intercept_mode_policy
from .utils.minimize_headers import minimize_headers
from .utils.response_handler import apply_response, bad_request, disable_transfer_encoding_chunked 
from .utils.rewrite import rewrite_request_response
from .utils.strategy import get_active_mode_strategy


LOG_ID = 'Record'

# Marks that this agent served a local fixture. Do not infer from
# X-Stoobly-Fixture-Path — upstream (e.g. a chained mock agent) may set that header.
_FIXTURE_MOCKED_METADATA_KEY = 'stoobly_fixture_mocked'

# Shared thread pool executor for record operations
# Limits concurrent record operations and integrates with asyncio event loop
#
# Shutdown handling not needed, this module will not be reloaded, 
# so we can safely use a global variable and not worry about it being recreated on each request
_record_executor = None
_MAX_WORKERS = 10

###
#
# 1. BEFORE_DEVELOP gets triggered
# 2. If fixtures.yml/public match: BEFORE_MOCK gets triggered and response is applied (no upstream)
#
def handle_request_record(context: ReplayContext) -> None:
    # To differentiate record rewrite rules, outbound request uses develop rules
    # Record rules are applied to the request and its response when storing
    handle_request_develop(context)

    # Check if scenario should be overwritten before recording new requests.
    # Must happen here (not in handle_response_record) because:
    # 1. Ensures scenario is cleared before any responses are recorded
    # 2. Works even for requests without responses (timeouts, errors, etc.)
    # 3. Avoids race conditions where multiple requests might record before clearing
    __try_overwrite_scenario(context.intercept_settings, context.flow.request)

    __try_mock_fixture(context)

###
# Mitmproxy responseheaders: start SSE tee + envelope create when policy allows,
# otherwise passthrough stream without buffering.
#
# Uses the same prepare → BEFORE_RECORD → upload → AFTER_RECORD path as
# __record_request, but sync so Response.id exists before body chunks arrive.
#
def handle_sse_record(context: RecordContext) -> None:
    flow = context.flow
    if flow.metadata.get(SSE_RESPONSE_ID_KEY):
        return

    intercept_settings = context.intercept_settings
    request: 'MitmproxyRequest' = flow.request

    active_record_policy = get_intercept_mode_policy(request, intercept_settings, mode.RECORD)
    if active_record_policy not in (record_policy.ALL, record_policy.API):
        return

    request_model = RequestModel(intercept_settings.settings)
    # SSE chunks are local-ORM-only; remote create shape cannot install the tee.
    if not request_model.is_local:
        Logger.instance(LOG_ID).debug('Skipping SSE record: remote request model is not supported')
        return

    created = __record_request_sync(context, request_model)
    request_uuid = None
    if created and created.get('list'):
        request_uuid = created['list'][0].get('uuid')
    start_sse_record(flow, request_uuid)

###
# 1. AFTER_DEVELOP gets triggered
# 2. BEFORE_RECORD gets triggered
# 3. AFTER_RECORD gets triggered
#
# When the request was served from a fixture, delegates to mock response lifecycle instead.
#
def handle_response_record(context: RecordContext):
    flow = context.flow
    intercept_settings = context.intercept_settings

    if __was_fixture_mocked(flow):
        handle_response_mock(MockContext(flow, intercept_settings))
        return

    # SSE: already created + streamed via responseheaders; do not buffer/chunk-encode or re-upload.
    if is_sse_flow(flow) or flow.metadata.get(SSE_RESPONSE_ID_KEY):
        finalize_sse_record(flow)
        handle_response_develop(context)
        return

    disable_transfer_encoding_chunked(flow.response)
    handle_response_develop(context)

    # Lazy import for runtime usage
    request: 'MitmproxyRequest' = flow.request
    request_model = RequestModel(intercept_settings.settings)

    active_record_policy = get_intercept_mode_policy(request, intercept_settings, mode.RECORD)
    Logger.instance(LOG_ID).debug(f"RecordPolicy: {active_record_policy}")

    if active_record_policy == record_policy.ALL:
        __record_request(context, request_model)
    elif active_record_policy == record_policy.API:
        response = flow.response
        content_type: str = response.headers.get('content-type')

        if content_type:
            if (
                is_json(content_type)
                or is_xml(content_type)
                or content_type.startswith('text/plain')
                or is_event_stream(content_type)
                or is_protobuf(content_type)
            ):
                __record_request(context, request_model)
    elif active_record_policy == record_policy.FOUND:
        res = inject_eval_request(request_model, intercept_settings)(request, [])

        if res.status_code != custom_response_codes.NOT_FOUND:
            __record_request(context, request_model)
    elif active_record_policy == record_policy.NOT_FOUND:
        res = inject_eval_request(request_model, intercept_settings)(request, [])

        if res.status_code == custom_response_codes.NOT_FOUND:
            __record_request(context, request_model)
    else:
        if active_record_policy != record_policy.NONE:
            return bad_request(
                flow,
                "Valid record policies: %s, Got: %s" %
                ([record_policy.ALL, record_policy.API, record_policy.FOUND, record_policy.NOT_FOUND], active_record_policy)
            )

def __prepare_record_flow(context: RecordContext) -> 'MitmproxyHTTPFlow':
    """Deepcopy + minimize + record rewrite. Shared by sync and async record."""
    flow = context.flow
    RequestTransformationEntryLogger.log_recording(flow.request, flow.request.url)

    flow_copy = deepcopy(flow)
    intercept_settings = context.intercept_settings

    active_record_strategy = get_active_mode_strategy(intercept_settings)
    if active_record_strategy == record_strategy.MINIMAL:
        minimize_headers(flow_copy)

    rewrite_request_response(flow_copy, intercept_settings.record_rewrite_rules, mode=mode.RECORD)
    return flow_copy

def __record_handler(context: RecordContext, flow_copy: 'MitmproxyHTTPFlow', request_model: RequestModel):
    intercept_settings = context.intercept_settings

    __record_hook_with_flow(lifecycle_hooks.BEFORE_RECORD, context, flow_copy)

    try:
        res = inject_upload_request(request_model, intercept_settings)(flow_copy)
    except Exception:
        res = None
    finally:
        __record_hook_with_flow(lifecycle_hooks.AFTER_RECORD, context, flow_copy)

    if res:
        InterceptedRequestsLogger.info("Record success", request=flow_copy.request, response=flow_copy.response)
    else:
        InterceptedRequestsLogger.error("Record failure", request=flow_copy.request, response=flow_copy.response)

    return res

def __record_request_sync(context: RecordContext, request_model: RequestModel):
    """Prepare + upload on the calling thread; returns create result (SSE needs Response.id)."""
    flow_copy = __prepare_record_flow(context)
    return __record_handler(context, flow_copy, request_model)

def __record_request(context: RecordContext, request_model: RequestModel):
    flow_copy = __prepare_record_flow(context)

    if os.environ.get(ENV) == TEST:
        __record_handler(context, flow_copy, request_model)
    else:
        # Use asyncio.run_in_executor to schedule record handler without blocking event loop
        # This integrates with mitmproxy's async event loop and limits thread usage
        try:
            loop = asyncio.get_running_loop()
            # Schedule the blocking I/O operation in a thread pool
            # This allows the event loop to process other requests while upload happens
            # When max_workers is reached, tasks are queued and processed as workers become available
            executor = __get_record_executor()
            loop.run_in_executor(executor, __record_handler, context, flow_copy, request_model)
        except RuntimeError:
            # No running event loop, fall back to threading for compatibility
            # This should rarely happen in mitmproxy context
            thread = threading.Thread(
                target=__record_handler,
                args=[context, flow_copy, request_model],
            )
            thread.start()

def __get_record_executor():
    """Get or create the shared thread pool executor for record operations."""
    global _record_executor
    if _record_executor is None:
        # Use a reasonable max_workers to limit resource usage
        # This allows multiple concurrent uploads without creating unlimited threads
        _record_executor = ThreadPoolExecutor(max_workers=_MAX_WORKERS, thread_name_prefix='request-record')
    return _record_executor

def __record_hook_with_flow(hook: str, context: RecordContext, flow: 'MitmproxyHTTPFlow'):
    original_flow = context.flow
    context.flow = flow
    try:
        __record_hook(hook, context)
    finally:
        context.flow = original_flow

def __record_hook(hook: str, context: RecordContext):
    intercept_settings: InterceptSettings = context.intercept_settings
    lifecycle_hooks_module = intercept_settings.lifecycle_hooks

    if hook in lifecycle_hooks_module:
        lifecycle_hooks_module[hook](context)

def __try_overwrite_scenario(intercept_settings: InterceptSettings, request: 'MitmproxyRequest'):
    # If record order header is set to overwrite, then make the scenario overwritable
    if intercept_settings.order_from_header == record_order.OVERWRITE:
        overwrite_id = request.headers.get(custom_headers.OVERWRITE_ID)

        if overwrite_id:
            scenario_key = intercept_settings.parsed_scenario_key
            scenario_model = intercept_settings.scenario_model

            if scenario_key and scenario_model:
                overwrite_scenario_with_lock(overwrite_id, scenario_key, scenario_model)
    elif intercept_settings.order == record_order.OVERWRITE:
        # If record order overwrite is set from settings.yml, then overwrite the scenario
        scenario_key = intercept_settings.parsed_scenario_key

        if scenario_key:
            overwrite_scenario(scenario_key)

def __try_mock_fixture(context: ReplayContext) -> bool:
    """Match fixtures.yml / public dir; on hit apply mock lifecycle and short-circuit upstream."""
    flow = context.flow
    intercept_settings = context.intercept_settings

    fixture = eval_fixtures(
        flow.request,
        public_directory_path=intercept_settings.public_directory_path,
        response_fixtures_path=intercept_settings.response_fixtures_path,
        scenario_key=lambda: intercept_settings.scenario_key,
        scenario_name=lambda: intercept_settings.scenario_name,
    )
    if not fixture:
        return False

    mock_context = MockContext(flow, intercept_settings)
    __mock_hook(lifecycle_hooks.BEFORE_MOCK, mock_context)
    apply_response(flow, fixture)
    handle_mock_success(mock_context)
    flow.metadata[_FIXTURE_MOCKED_METADATA_KEY] = True
    return True

def __was_fixture_mocked(flow: 'MitmproxyHTTPFlow') -> bool:
    return bool(flow.metadata.get(_FIXTURE_MOCKED_METADATA_KEY))

def __mock_hook(hook: str, context: MockContext):
    intercept_settings: InterceptSettings = context.intercept_settings
    lifecycle_hooks_module = intercept_settings.lifecycle_hooks

    if hook in lifecycle_hooks_module:
        lifecycle_hooks_module[hook](context)
