from stoobly_agent.cli import run


class TestRunCertsOption:
  def test_certs_option_is_multiple(self):
    certs_option = next(param for param in run.params if param.name == 'certs')
    assert certs_option.multiple is True

  def test_accepts_multiple_certs(self):
    ctx = run.make_context(
      'run',
      [
        '--headless',
        '--proxyless',
        '--certs', 'primary.pem',
        '--certs', 'alias.pem',
      ],
    )
    assert ctx.params['certs'] == ('primary.pem', 'alias.pem')

  def test_omitted_certs_is_empty_tuple(self):
    ctx = run.make_context('run', ['--headless', '--proxyless'])
    assert ctx.params['certs'] == ()
