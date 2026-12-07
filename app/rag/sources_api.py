def show_source(source: str) -> dict[str, str]:
    return _prepare_source(source)


def _prepare_source(source: str) -> dict[str, str]:
    return _read_source(source.strip())


def _read_source(source: str) -> dict[str, str]:
    with open(source, encoding="utf-8") as stream:
        return {"source": source, "content": stream.read(128_000)}
