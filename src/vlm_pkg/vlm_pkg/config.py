"""Load private dotenv configuration without packaging credentials."""

import os
from pathlib import Path

from dotenv import load_dotenv


def load_api_key(env_file=''):
    """Load dotenv while preserving existing environment variables."""
    if env_file:
        path = Path(env_file).expanduser()
        if not path.is_file():
            raise ValueError(f'Environment file not found: {path}')
        load_dotenv(path, override=False)
    else:
        candidates = (
            Path.cwd() / 'src' / 'vlm_pkg' / '.env',
            Path.cwd() / '.env',
            Path(__file__).resolve().parents[1] / '.env',
        )
        for path in candidates:
            if path.is_file():
                load_dotenv(path, override=False)
                break
    key = os.environ.get('GROQ_API_KEY', '').strip()
    if not key or key == 'your-groq-api-key':
        raise ValueError('Set GROQ_API_KEY in src/vlm_pkg/.env or environment')
    return key
