"""quota-bar: desktop status-bar chip + read-only /quota backend (dashboard/plugin_api.py).

No agent tools or hooks; register() exists so the Python loader accepts the package.
"""


def register(ctx):  # noqa: ARG001 - nothing agent-side to register
    return None
