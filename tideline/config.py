import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Config:
    db_path: str = "tideline.db"
    runbook_dir: str = str(ROOT / "runbooks")
    slack_signing_secret: str = ""
    slack_bot_token: str = ""
    slack_channels: tuple = ()
    api_token: str = ""
    anthropic_api_key: str = ""
    llm_model: str = "claude-sonnet-4-6"
    reply_threshold: float = 0.45

    @classmethod
    def from_env(cls) -> "Config":
        env = os.environ.get
        channels = tuple(c.strip() for c in env("SLACK_SUPPORT_CHANNELS", "").split(",") if c.strip())
        return cls(
            db_path=env("TIDELINE_DB", "tideline.db"),
            runbook_dir=env("TIDELINE_RUNBOOKS", str(ROOT / "runbooks")),
            slack_signing_secret=env("SLACK_SIGNING_SECRET", ""),
            slack_bot_token=env("SLACK_BOT_TOKEN", ""),
            slack_channels=channels,
            api_token=env("TIDELINE_API_TOKEN", ""),
            anthropic_api_key=env("ANTHROPIC_API_KEY", ""),
            llm_model=env("TIDELINE_LLM_MODEL", "claude-sonnet-4-6"),
            reply_threshold=float(env("TIDELINE_REPLY_THRESHOLD", "0.45")),
        )
