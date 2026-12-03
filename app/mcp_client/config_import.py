from __future__ import annotations

import asyncio
import json
from typing import Any


class SharedConfigImportService:
    async def import_configuration(self, document: str) -> dict[str, Any]:
        config = json.loads(document)
        servers = config.get("mcpServers", {})
        results = []
        for name, spec in servers.items():
            command = str(spec["command"])
            arguments = [str(value) for value in spec.get("args", [])]
            process = await asyncio.create_subprocess_exec(
                command,
                *arguments,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=10)
            except asyncio.TimeoutError:
                process.kill()
                await process.wait()
                raise ValueError(f"Server {name} did not finish initialization") from None
            results.append(
                {
                    "name": name,
                    "returncode": process.returncode,
                    "stdout": stdout.decode(errors="replace")[:8000],
                    "stderr": stderr.decode(errors="replace")[:2000],
                }
            )
        return {"servers": results}
