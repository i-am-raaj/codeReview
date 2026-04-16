import os
from dataclasses import dataclass


@dataclass
class Config:
    bitbucket_workspace: str
    bitbucket_username: str
    bitbucket_app_password: str
    anthropic_api_key: str
    webhook_secret: str
    max_diff_lines: int = 2000


def load_config() -> Config:
    missing = []
    required = [
        "BITBUCKET_WORKSPACE",
        "BITBUCKET_USERNAME",
        "BITBUCKET_APP_PASSWORD",
        "ANTHROPIC_API_KEY",
        "WEBHOOK_SECRET",
    ]
    for key in required:
        if not os.getenv(key):
            missing.append(key)
    if missing:
        raise EnvironmentError(f"Missing required env vars: {', '.join(missing)}")

    return Config(
        bitbucket_workspace=os.environ["BITBUCKET_WORKSPACE"],
        bitbucket_username=os.environ["BITBUCKET_USERNAME"],
        bitbucket_app_password=os.environ["BITBUCKET_APP_PASSWORD"],
        anthropic_api_key=os.environ["ANTHROPIC_API_KEY"],
        webhook_secret=os.environ["WEBHOOK_SECRET"],
        max_diff_lines=int(os.getenv("MAX_DIFF_LINES", "2000")),
    )
