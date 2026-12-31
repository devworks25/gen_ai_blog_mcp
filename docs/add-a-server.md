# Add a tool or a server

## Add a tool to an existing server

1. Add the API call to the area's `api.py` in `servers/<area>/`. Use `send_signed_in` if the API needs a person, and `send_request` if not.
2. Add the function to the area's `server.py`, with `@server.tool(...)` above it like the others. Its name is the tool's name, and its docstring is what the AI assistant reads to choose the tool and fill in the values.
3. Add a test in `tests/unit`, and the tool's name to the list in `test_gateway.py`.

## Add a server

1. Create a folder in `servers/` with an empty `__init__.py`, a `server.py` and an `api.py` with its blog API calls. The tools, resources and prompts of the area all go into `server.py`, marked with `@server.tool`, `@server.resource` and `@server.prompt`. Add a `schemas.py` only for formats that other servers use too, or that would make `server.py` hard to read.
2. Add its server to one of the lists in `gateway/registry.py`: `PUBLIC_SERVERS`, or `SIGNED_IN_SERVERS` if it acts as a person.

Tool names must be unique across all servers. A test checks this.

The annotations in each `server.py` tell AI apps whether a tool only reads, adds something or replaces something. Choose them honestly, because apps use them to decide when to ask the person first.
