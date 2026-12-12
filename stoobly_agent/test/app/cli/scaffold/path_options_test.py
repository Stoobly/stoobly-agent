import os

from stoobly_agent.app.cli.scaffold.path_options import (
  expand_options,
  expand_path_value,
  relativize_options,
  relativize_path_value,
)


class TestRelativizePathValue:
  def test_absolute_path_relative_to_config_dir(self, tmp_path):
    config_dir = tmp_path / '.stoobly'
    app_dir = tmp_path
    config_dir.mkdir()

    assert relativize_path_value(str(app_dir), str(config_dir)) == '..'

  def test_cwd_relative_path_resolved_then_relativized(self, tmp_path, monkeypatch):
    project = tmp_path / 'project'
    app_dir = project / 'my-project'
    config_dir = app_dir / '.stoobly'
    context_dir = project / 'apps' / 'web'
    config_dir.mkdir(parents=True)
    context_dir.mkdir(parents=True)

    monkeypatch.chdir(project)

    assert relativize_path_value('my-project', str(config_dir)) == '..'
    assert relativize_path_value('apps/web', str(config_dir)) == '../../apps/web'

  def test_home_path_expanded(self, tmp_path, monkeypatch):
    home = tmp_path / 'home'
    home.mkdir()
    monkeypatch.setenv('HOME', str(home))
    monkeypatch.setenv('USERPROFILE', str(home))
    target = home / 'svc'
    target.mkdir()
    config_dir = tmp_path / '.stoobly'
    config_dir.mkdir()

    # expanduser('~') honors HOME when the process home is overridden.
    monkeypatch.setattr(os.path, 'expanduser', lambda path: path.replace('~', str(home), 1) if path.startswith('~') else path)

    assert relativize_path_value('~/svc', str(config_dir)) == os.path.relpath(
      str(target), str(config_dir)
    ).replace('\\', '/')

  def test_uses_posix_separators(self, tmp_path, monkeypatch):
    config_dir = tmp_path / '.stoobly'
    config_dir.mkdir()
    monkeypatch.setattr(
      os.path,
      'relpath',
      lambda path, start=None: '..\\apps\\web',
    )

    assert relativize_path_value(str(tmp_path / 'apps' / 'web'), str(config_dir)) == '../apps/web'


class TestExpandPathValue:
  def test_relative_resolves_against_config_dir(self, tmp_path):
    config_dir = tmp_path / '.stoobly'
    config_dir.mkdir()
    assert expand_path_value('..', str(config_dir)) == os.path.normpath(str(tmp_path))

  def test_absolute_unchanged(self, tmp_path):
    path = str(tmp_path / 'abs')
    assert expand_path_value(path, str(tmp_path / '.stoobly')) == path


class TestOptionsRoundTrip:
  def test_relativize_then_expand_restores_absolute(self, tmp_path, monkeypatch):
    project = tmp_path / 'project'
    app_dir = project / 'app'
    config_dir = app_dir / '.stoobly'
    context = project / 'apps' / 'web'
    socket = app_dir / 'docker.sock'
    config_dir.mkdir(parents=True)
    context.mkdir(parents=True)
    socket.touch()

    monkeypatch.chdir(project)
    options = {
      'app_dir_path': 'app',
      'context_dir_path': ['apps/web'],
      'docker_socket_path': 'app/docker.sock',
      'hostname': 'api.example.com',
    }
    stored = relativize_options(options, str(config_dir))
    assert stored['app_dir_path'] == '..'
    assert stored['context_dir_path'] == ['../../apps/web']
    assert stored['docker_socket_path'] == '../docker.sock'
    assert stored['hostname'] == 'api.example.com'

    expanded = expand_options(stored, str(config_dir))
    assert expanded['app_dir_path'] == os.path.abspath(str(app_dir))
    assert expanded['context_dir_path'] == [os.path.abspath(str(context))]
    assert expanded['docker_socket_path'] == os.path.abspath(str(socket))
