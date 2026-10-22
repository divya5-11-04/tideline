import os
import tempfile
from datetime import datetime, timezone

from tideline.app import create_app
from tideline.config import Config

NOW = datetime(2026, 3, 15, 12, 0, 0, tzinfo=timezone.utc)
SECRET = "test-signing-secret"


def make_app(**overrides):
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    cfg = Config(db_path=path, slack_signing_secret=SECRET, **overrides)
    app = create_app(cfg, now_fn=lambda: NOW)
    app.config["TESTING"] = True
    return app, path
