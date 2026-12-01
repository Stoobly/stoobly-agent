from stoobly_agent.app.cli.types.snapshot_context import SnapshotContext

def handle_before_snapshot_change(snapshot_context: SnapshotContext):
  request = snapshot_context.request
  response = snapshot_context.response

  # Modify the request/response objects
  request.headers['X-Test'] = '1'
  response.content = b'Test'

  # Use setters to mark as dirty so the service will automatically commit
  snapshot_context.request = request
  snapshot_context.response = response
