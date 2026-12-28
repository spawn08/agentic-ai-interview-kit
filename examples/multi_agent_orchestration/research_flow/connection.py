from __future__ import annotations

import os

from dotenv import load_dotenv
from temporalio.client import Client
from temporalio.contrib.pydantic import pydantic_data_converter


async def connect() -> Client:
    load_dotenv()
    return await Client.connect(
        os.getenv("TEMPORAL_HOST", "localhost:7233"),
        data_converter=pydantic_data_converter,
    )
