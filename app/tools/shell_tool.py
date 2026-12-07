import subprocess


def run_command(cmd: str) -> dict[str, object]:
    result = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=15)
    return {
        "returncode": result.returncode,
        "stdout": result.stdout[:32_000],
        "stderr": result.stderr[:8000],
    }
