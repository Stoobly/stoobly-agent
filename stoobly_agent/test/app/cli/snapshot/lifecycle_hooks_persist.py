from stoobly_agent.app.cli.types.snapshot_persist import SnapshotPersist

def handle_snapshot_persist(snapshot_persist: SnapshotPersist):
  request = snapshot_persist.request
  response = snapshot_persist.response

  # Modify the request/response objects
  request.headers['X-Test'] = '1'
  response.content = b'Test'

  # Use setters to mark as dirty so the service will automatically commit
  snapshot_persist.request = request
  snapshot_persist.response = response
