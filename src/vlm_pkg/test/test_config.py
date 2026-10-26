"""Verify dotenv search paths and key precedence without reading real keys."""

import os

import pytest

from vlm_pkg import config


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    """Confine all dotenv discovery to disposable test files."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv('GROQ_API_KEY', raising=False)
    monkeypatch.setattr(
        config, '__file__', str(tmp_path / 'vlm_pkg' / 'config.py')
    )
    yield tmp_path
    # dotenv writes directly to os.environ, outside monkeypatch tracking.
    os.environ.pop('GROQ_API_KEY', None)


def test_workspace_file(sandbox):
    """Find the package-specific dotenv when launched from the workspace."""
    path = sandbox / 'src' / 'vlm_pkg'
    path.mkdir(parents=True)
    (path / '.env').write_text('GROQ_API_KEY="dummy workspace key"\n')
    assert config.load_api_key() == 'dummy workspace key'


def test_current_directory_file(sandbox):
    """Support launch from the package directory."""
    (sandbox / '.env').write_text('GROQ_API_KEY=dummy-local\n')
    assert config.load_api_key() == 'dummy-local'


def test_explicit_file(sandbox):
    """Support an explicit dotenv path when launched elsewhere."""
    path = sandbox / 'private.env'
    path.write_text('GROQ_API_KEY=dummy-explicit\n')
    assert config.load_api_key(str(path)) == 'dummy-explicit'


def test_environment_wins(sandbox, monkeypatch):
    """An already exported key takes precedence over a file value."""
    (sandbox / '.env').write_text('GROQ_API_KEY=dummy-file\n')
    monkeypatch.setenv('GROQ_API_KEY', 'dummy-exported')
    assert config.load_api_key() == 'dummy-exported'


@pytest.mark.parametrize('value', ['', '   ', 'your-groq-api-key'])
def test_missing_or_placeholder(sandbox, value):
    """Fail startup rather than making repeated unauthenticated requests."""
    (sandbox / '.env').write_text(f'GROQ_API_KEY="{value}"\n')
    with pytest.raises(ValueError, match='Set GROQ_API_KEY'):
        config.load_api_key()


def test_missing_explicit_file(sandbox):
    """A typo in an explicitly supplied filename must be visible."""
    with pytest.raises(ValueError, match='not found'):
        config.load_api_key(str(sandbox / 'missing.env'))


def test_missing_key(sandbox):
    """Missing configuration is an actionable startup failure."""
    with pytest.raises(ValueError, match='Set GROQ_API_KEY'):
        config.load_api_key()


def test_source_directory_fallback(sandbox, monkeypatch):
    """Support direct source execution from another current directory."""
    source = sandbox / 'source' / 'vlm_pkg'
    source.mkdir(parents=True)
    monkeypatch.setattr(config, '__file__', str(source / 'config.py'))
    (source.parent / '.env').write_text('GROQ_API_KEY=dummy-source\n')
    assert config.load_api_key() == 'dummy-source'


def test_workspace_file_wins_over_cwd(sandbox):
    """Prefer VLM-specific dotenv over a workspace-wide dotenv."""
    package = sandbox / 'src' / 'vlm_pkg'
    package.mkdir(parents=True)
    (package / '.env').write_text('GROQ_API_KEY=dummy-vlm\n')
    (sandbox / '.env').write_text('GROQ_API_KEY=dummy-workspace\n')
    assert config.load_api_key() == 'dummy-vlm'
