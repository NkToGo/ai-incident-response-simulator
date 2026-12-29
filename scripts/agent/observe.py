"""Isolated driver for the OpenTelemetry demo agent image."""

import asyncio
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
import secrets
import sys
import threading
from uuid import UUID


class Recommendations(BaseHTTPRequestHandler):
    def do_GET(self):
        for product, items in self.server.catalog.items():
            if self.path == f"/api/recommendations?productIds={product}":
                self.server.visits.append(product)
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps([{"id": item} for item in items]).encode())
                return
        self.send_error(404)

    def log_message(self, *args):
        pass


def items(message):
    if message.status != "success":
        raise ValueError("Tool failed.")
    return [row["id"] for row in json.loads(message.content)]


def project(messages, visits):
    """Use the returned history from one invocation with no prior conversation."""
    first, *rest = messages
    if first.type != "human":
        raise ValueError("Missing request.")
    request = UUID(first.id).hex[:12]
    events = []
    for msg in rest:
        if msg.type == "tool":
            event = dict(event="completed", call=msg.tool_call_id, tool=msg.name, items=items(msg))
        elif msg.type == "ai" and msg.tool_calls:
            call, = msg.tool_calls
            event = dict(event="requested", call=call["id"], tool=call["name"],
                         product=call["args"]["product_id"])
        elif msg.type == "ai":
            event = dict(event="answered", shared=json.loads(msg.content))
        else:
            raise ValueError("Unexpected message.")
        events.append({"request": request, **event})
    if visits != [e["product"] for e in events if e["event"] == "requested"]:
        raise ValueError("HTTP calls do not match the requested products.")
    return dict(request=request, products=json.loads(first.content), events=events)


def run(server, repeat):
    # The demo reads the endpoint at import time. No provider or telemetry setup.
    os.environ.update(APPLICATION_ENDPOINT=f"127.0.0.1:{server.server_port}", NO_PROXY="127.0.0.1",
                      MCP_ENABLED="False", USE_VCR="False", OTEL_SDK_DISABLED="true")
    from fastapi import HTTPException
    from langchain_core.language_models import BaseChatModel
    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
    from langchain_core.outputs import ChatGeneration, ChatResult
    from langgraph.checkpoint.memory import InMemorySaver
    from langgraph.errors import GraphRecursionError
    from src.agents import agents

    class Compare(BaseChatModel):
        """Script the choices. The demo agent must execute the tools."""

        @property
        def _llm_type(self):
            return "scripted-comparison"

        def bind_tools(self, tools, **kwargs):
            if [tool.name for tool in tools] != ["get_recommendations"]:
                raise ValueError("Unexpected tools.")
            return self

        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            products = json.loads(next(m.content for m in messages if isinstance(m, HumanMessage)))
            results = [items(m) for m in messages if isinstance(m, ToolMessage)]
            if repeat or len(results) < len(products):
                call = {"name": "get_recommendations", "id": secrets.token_hex(6),
                        "args": {"product_id": products[len(results) % len(products)]}}
                reply = AIMessage(content="", tool_calls=[call])
            else:
                shared = sorted(set(results[0]).intersection(*results[1:]))
                reply = AIMessage(content=json.dumps(shared))
            return ChatResult(generations=[ChatGeneration(message=reply)])

    class Shop(agents.Agent):
        async def get_tool_list(self):
            return [t for t in await super().get_tool_list() if t.name == "get_recommendations"]

    # The handler returns no history on failure. Keep the graph's last state in memory.
    create_agent = agents.create_agent
    snapshots = InMemorySaver()
    config = {"configurable": {"thread_id": "shop"}}

    def instrument(*args, **kwargs):
        return create_agent(*args, **kwargs, checkpointer=snapshots).with_config(config)

    agents.create_agent = instrument
    agents.ChatLLM = Compare
    prompt = agents.ChatRequest(message=json.dumps(list(server.catalog)))
    try:
        result = asyncio.run(Shop().handle_prompt(prompt))
    except HTTPException as error:
        if not isinstance(error.__cause__, GraphRecursionError):
            raise
        history = snapshots.get(config)["channel_values"]["messages"]
        record = project(history, server.visits)
        record["events"].append(dict(request=record["request"], event="stopped",
                                     status=error.status_code))
        return record
    return project(result["response"]["messages"], server.visits)


if __name__ == "__main__":
    with HTTPServer(("127.0.0.1", 0), Recommendations) as server:
        server.catalog = json.load(sys.stdin)
        server.visits = []
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with redirect_stdout(sys.stderr):
                record = run(server, "--repeat" in sys.argv[1:])
            print(json.dumps(record))
        finally:
            server.shutdown()
