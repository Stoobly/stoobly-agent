import os

from stoobly_agent.app.cli.scaffold.path_options import (
  expand_options,
  expand_path_value,
  relativize_absolute_options,
  relativize_absolute_path_value,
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


class TestRelativizeAbsolutePathValue:
  def test_absolute_becomes_relative(self, tmp_path):
    config_dir = tmp_path / '.stoobly'
    config_dir.mkdir()
    assert relativize_absolute_path_value(str(tmp_path), str(config_dir)) == '..'

  def test_tilde_expanded_then_relativized(self, tmp_path, monkeypatch):
    home = tmp_path / 'home'
    app = home / 'github' / 'scaffold' / '2.8.0-rc'
    config_dir = app / '.stoobly'
    config_dir.mkdir(parents=True)
    monkeypatch.setenv('HOME', str(home))
    monkeypatch.setattr(
      os.path,
      'expanduser',
      lambda path: path.replace('~', str(home), 1) if path.startswith('~') else path,
    )

    assert relativize_absolute_path_value(
      '~/github/scaffold/2.8.0-rc', str(config_dir)
    ) == '..'
    assert relativize_absolute_path_value(
      '~/github/scaffold/2.8.0-rc/apps/app-1', str(config_dir)
    ) == '../apps/app-1'

  def test_relative_preserved(self, tmp_path, monkeypatch):
    config_dir = tmp_path / 'app' / '.stoobly'
    config_dir.mkdir(parents=True)
    # cwd elsewhere so abspath('..') would resolve incorrectly if misused
    monkeypatch.chdir(tmp_path)
    assert relativize_absolute_path_value('..', str(config_dir)) == '..'
    assert relativize_absolute_path_value('../apps/web', str(config_dir)) == '../apps/web'

  def test_options_only_rewrites_absolutes(self, tmp_path):
    config_dir = tmp_path / '.stoobly'
    config_dir.mkdir()
    options = {
      'app_dir_path': str(tmp_path),
      'context_dir_path': ['../apps/web', str(tmp_path / 'ctx')],
      'hostname': 'api.example.com',
    }
    result = relativize_absolute_options(options, str(config_dir))
    assert result['app_dir_path'] == '..'
    assert result['context_dir_path'] == ['../apps/web', '../ctx']
    assert result['hostname'] == 'api.example.com'


class TestHostPathOptions:
  """Host paths outside the project stay absolute so they resolve at any folder depth (#1006)."""

  def test_socket_outside_project_stays_absolute(self, tmp_path):
    config_dir = tmp_path / 'project' / '.stoobly'
    config_dir.mkdir(parents=True)
    socket = str(tmp_path / 'docker.sock')

    assert relativize_options({'docker_socket_path': socket}, str(config_dir)) == {'docker_socket_path': socket}
    assert relativize_absolute_options({'docker_socket_path': socket}, str(config_dir)) == {'docker_socket_path': socket}

  def test_socket_saved_relative_by_older_versions_becomes_absolute(self, tmp_path):
    config_dir = tmp_path / 'project' / '.stoobly'
    config_dir.mkdir(parents=True)

    options = relativize_absolute_options({'docker_socket_path': '../../docker.sock'}, str(config_dir))
    assert options == {'docker_socket_path': str(tmp_path / 'docker.sock')}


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
