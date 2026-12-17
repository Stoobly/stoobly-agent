# Request Logging System

## Overview
The request logging system captures intercepted HTTP requests during workflow execution (mock, record, test). Logs are stored as JSON files and can be viewed/managed via CLI commands.

There are two distinct CLI command paths:
- **Non-scaffold**: `stoobly-agent request log` - For direct proxy usage without scaffold
- **Scaffold**: `stoobly-agent scaffold request log` - For scaffold-based workflows with workflow/namespace support

## Key Files
- **Logger package**: [stoobly_agent/lib/intercepted_requests/](../stoobly_agent/lib/intercepted_requests/) - Request logging package
  - [logger.py](../stoobly_agent/lib/intercepted_requests/logger.py) - Core `InterceptedRequestsLogger` base class
  - [json_formatter.py](../stoobly_agent/lib/intercepted_requests/json_formatter.py) - `JSONFormatter` for structured JSON log output
  - [scaffold_logger.py](../stoobly_agent/lib/intercepted_requests/scaffold_logger.py) - `ScaffoldInterceptedRequestsLogger` with workflow/namespace support
  - [simple_logger.py](../stoobly_agent/lib/intercepted_requests/simple_logger.py) - `SimpleInterceptedRequestsLogger` for non-scaffold usage
- **Non-scaffold CLI**: [stoobly_agent/app/cli/request_cli.py](../stoobly_agent/app/cli/request_cli.py) - `request log path`, `request log list`, `request log truncate`
- **Scaffold CLI**: [stoobly_agent/app/cli/scaffold_request_log_cli.py](../stoobly_agent/app/cli/scaffold_request_log_cli.py) - `scaffold request log path`, `scaffold request log list`, `scaffold request log truncate` (registered into `scaffold_cli.py`)
- **Mock Handler**: [stoobly_agent/app/proxy/handle_mock_service.py](../stoobly_agent/app/proxy/handle_mock_service.py) - Logs "Mock success" and "Mock failure"
- **Test Handler**: [stoobly_agent/app/proxy/handle_test_service.py](../stoobly_agent/app/proxy/handle_test_service.py) - Keeps mock logging and appends Test success/failure/skipped report rows; sets `X-Stoobly-Request-Log-Row-Id`

## Log File Path Structure

### Non-scaffold (Simple) Mode
Logs are stored at: `{data_dir}/tmp/logs/requests.json`

Example path: `.stoobly/tmp/logs/requests.json`

### Scaffold Mode
Logs are stored at: `{data_dir}/tmp/{namespace}/logs/{workflow}.requests.json`

When a `WorkflowNamespace` object is provided: `{workflow_namespace.path}/logs/{workflow}.requests.json`

Example paths:
- Mock workflow: `.stoobly/tmp/mock/logs/mock.requests.json`
- Test workflow: `.stoobly/tmp/test/logs/test.requests.json`
- Custom namespace: `.stoobly/tmp/prod-ns/logs/mock.requests.json`

## Path Resolution Logic
The `_get_file_path()` class method on `ScaffoldInterceptedRequestsLogger` determines the log file path:
1. If `workflow_namespace` object is provided → `{workflow_namespace.path}/logs/{workflow}.requests.json`
2. Otherwise → resolve `tmp_dir_path` from `data_dir_path` (or default `DataDir`), then:
   - `workflow` (`wf`): use `workflow` param if given, otherwise fall back to `WORKFLOW_NAME` env var or `settings.proxy.intercept.mode`
   - `namespace` (`ns`): use `namespace` param if given, otherwise fall back to `workflow` param, then `WORKFLOW_NAMESPACE` env var, or the resolved workflow name
   - Path: `{tmp_dir_path}/{ns}/logs/{wf}.requests.json`

## CLI Usage

### Non-scaffold Commands (Simple Mode)
```bash
# Get log file path
stoobly-agent request log path --context-dir-path ./path/.stoobly

# List log entries
stoobly-agent request log list --context-dir-path ./path/.stoobly

# Truncate log entries
stoobly-agent request log truncate --context-dir-path ./path/.stoobly
```

### Scaffold Commands
`workflow_name` is a **required positional argument** for all scaffold request log commands.

```bash
# List logs for a workflow (namespace defaults to workflow name)
stoobly-agent scaffold request log list mock --context-dir-path ./path/.stoobly
stoobly-agent scaffold request log list test --context-dir-path ./path/.stoobly

# List logs for a workflow with a custom namespace
stoobly-agent scaffold request log list mock --namespace prod-ns --context-dir-path ./path/.stoobly

# Get log file path
stoobly-agent scaffold request log path mock --context-dir-path ./path/.stoobly

# Truncate logs
stoobly-agent scaffold request log truncate mock --context-dir-path ./path/.stoobly
stoobly-agent scaffold request log truncate test --context-dir-path ./path/.stoobly
```

## Log Entry Fields
Each log entry includes:
- `timestamp` - ISO format timestamp
- `level` - Log level (INFO, ERROR, etc.)
- `message` - Log message ("Mock success", "Mock failure", "Test success", "Test failure", "Test skipped", etc.)
- `row_id` - Globally unique UUID for the entry (used by `X-Stoobly-Request-Log-Row-Id`)
- `method` - HTTP method (GET, POST, etc.)
- `url` - Request URL
- `status_code` - HTTP response status code
- `latency_ms` - Request latency in milliseconds
- `user_agent` - User-Agent header value
- `scenario_key` - Stoobly scenario key
- `scenario_name` - Scenario name (if available)
- `service_name` - Scaffold service name (if set)
- `namespace` - Workflow namespace (if set)
- `context_dir_path` - Stoobly context directory path (only when `APP_DIR != CONTEXT_DIR`)
- `request_key` - Stoobly request key (if available)
- `fixture_path` - Path to response fixture (if used)
- `test_title` - Test title from request headers (if set)

### Test report fields
Test mode keeps Mock success/failure rows and appends an additional test-report row:
- `passed` / `skipped` / `strategy` / `log` — always present on Test success/failure/skipped rows
- `expected_response` / `expected_latency` / `expected_status_code` — only when `passed` is false, the test was not skipped, and `strategy` is not `contract`
- `expected_response` is a JSON-safe envelope: `{ "format": "json"|"text"|"base64", "data": ... }`

## Test Files
- [stoobly_agent/test/lib/intercepted_requests/logger_test.py](../stoobly_agent/test/lib/intercepted_requests/logger_test.py) - Unit tests for logger, formatter, and path handling
- [stoobly_agent/test/app/cli/request/request_log_test.py](../stoobly_agent/test/app/cli/request/request_log_test.py) - CLI integration tests
