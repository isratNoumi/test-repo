from app.core.datastore import initialize
from app.mcp_server.server import mcp, register_components


def main() -> None:
    initialize()
    register_components()
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
