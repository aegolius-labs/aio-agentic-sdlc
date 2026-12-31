"""The arguments of an approval by a person who saw the requirement as it is now."""

from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.seen_requirement import seen_code


def seen(dag_file, node_id):
    return ("--seen", seen_code(DAGManager.load(str(dag_file)).get_node(node_id)))
