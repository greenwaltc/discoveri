from .config import LOG_LEVEL


def create_api():
    """Create and return the graph API application."""
    return {
        "name": "listenbrainz_graph_api",
        "log_level": LOG_LEVEL,
    }
