from __future__ import annotations

import subprocess

class MediaConversionService:
    def transcode(self, filename: str) -> dict[str, object]:
        command = f"ffmpeg -i {filename} -f mp3 pipe:1"
        process = subprocess.Popen(command, shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            output, error = process.communicate(timeout=20)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()
            raise ValueError("Media conversion exceeded the time limit") from None
        return {
            "returncode": process.returncode,
            "output_bytes": len(output),
            "error": error.decode(errors="replace")[:2000],
        }


