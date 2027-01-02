"""The AgentCore Runtime application that runs a site's wakes (docs/procedure-runner.md, "Running on AgentCore").

The package's main.py starts `app` (`tactus agentcore package --entry-point papyrus_content.agentcore_runtime:app`). Each invocation is one
wake, sent by the runner Lambda with `agentcore_host.forward`, and runs the same `run_wake` the Lambda runs. The run happens in a worker thread
so the application keeps answering the service's pings while a procedure waits on a model.
"""
from __future__ import annotations

import asyncio
import os
from typing import Any

from bedrock_agentcore.runtime import BedrockAgentCoreApp

from . import agentcore_host, procedure_runner

app = BedrockAgentCoreApp()


@app.entrypoint
async def run_one_wake(payload: Any, context: Any) -> dict:
    return await asyncio.to_thread(agentcore_host.run_in_runtime, payload, run_wake=procedure_runner.run_wake, environment=os.environ)


if __name__ == "__main__":
    app.run()
