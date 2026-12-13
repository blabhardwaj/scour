import sys

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

from scour.agent import graph, intake
from scour.analysis import brief
from scour.sources import base

LEGACY_MODULES = {"intake": intake, "agent": graph, "jobs": base, "market_brief": brief}


def serializer():
    for name, module in LEGACY_MODULES.items():
        sys.modules.setdefault(name, module)
    renamed = {module.__name__: name for name, module in LEGACY_MODULES.items()}
    legacy = [(renamed[module], name) for module, name in graph.SERIALIZED_TYPES]
    return JsonPlusSerializer(allowed_msgpack_modules=graph.SERIALIZED_TYPES + legacy)
