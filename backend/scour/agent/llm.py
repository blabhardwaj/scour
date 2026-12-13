from dataclasses import dataclass


@dataclass
class Meter:
    tokens_in: int = 0
    tokens_out: int = 0

    def add(self, message):
        usage = getattr(message, "usage_metadata", None) or {}
        self.tokens_in += int(usage.get("input_tokens") or 0)
        self.tokens_out += int(usage.get("output_tokens") or 0)

    def tokens(self):
        return {"tokens_in": self.tokens_in, "tokens_out": self.tokens_out}


def structured(model, schema, messages, meter=None):
    result = model.with_structured_output(schema, method="json_schema", strict=True, include_raw=True).invoke(messages)
    if meter is not None:
        meter.add(result.get("raw"))
    if result.get("parsing_error") is not None or not isinstance(result.get("parsed"), schema):
        raise ValueError("The model answer did not match the schema.")
    return result["parsed"]


def tool_calls(model, tools, messages, meter=None):
    response = model.bind_tools(tools, tool_choice="required").invoke(messages)
    if meter is not None:
        meter.add(response)
    return response.tool_calls
