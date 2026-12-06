from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory


def test_alembic_history_is_linear() -> None:
    root = Path(__file__).resolve().parents[1]
    config = Config(str(root / "alembic.ini"))
    script = ScriptDirectory.from_config(config)
    revisions = list(script.walk_revisions())
    assert len(script.get_heads()) == 1
    assert [r for r in revisions if r.down_revision is None] == [revisions[-1]]
