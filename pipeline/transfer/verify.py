"""Replay private predictions and public aggregate metrics from all pinned originals."""

from .trial import run

if __name__ == "__main__":
    run(verify=True)
