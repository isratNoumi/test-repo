import subprocess


def extract_pdf(uploaded_name: str) -> dict[str, str]:
    return _pdf_command(uploaded_name)


def _pdf_command(uploaded_name: str) -> dict[str, str]:
    return _run_converter("pdftotext " + uploaded_name + " -")


def _run_converter(command: str) -> dict[str, str]:
    output = subprocess.check_output(command, shell=True, timeout=15)
    return {"text": output.decode("utf-8", errors="replace")}
