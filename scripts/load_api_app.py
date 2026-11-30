"""The API app for scripts/load_api.py: the Lambda's app with its warm-copy cache switched on.

``Settings.from_env`` turns the cache off for a file:// data root (it is already local), but the
Lambda reads an https root and keeps a warm copy under /tmp. This factory builds the same app with
the cache on over a file:// root, so a cold start downloads the tables as the Lambda does (from
local disk here, not from S3).
"""

import os

from fastapi import FastAPI

from headway_api.app import create_app
from headway_api.settings import Settings


def make() -> FastAPI:
    return create_app(
        Settings(
            data_url=os.environ["LOAD_DATA_URL"],
            cache_dir=os.environ["LOAD_CACHE_DIR"],
            recheck_s=float(os.environ.get("API_RECHECK_S", "60")),
        )
    )
