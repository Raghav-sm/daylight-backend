from fastmcp import FastMCP
from fastmcp.server.auth import RemoteAuthProvider
from fastmcp.server.dependencies import get_access_token
from fastmcp.tools import FunctionTool
from mcp.types import Icon, ToolAnnotations

from app.assistant.actions import run_action
from app.assistant.tool_inputs import READ_TOOLS, TOOL_INPUTS
from app.assistant.tools import TOOL_DESCRIPTIONS
from app.config import BACKEND_PUBLIC_URL, FRONTEND_PUBLIC_URL
from app.database import SessionLocal
from app.mcp.auth import DaylightTokenVerifier

auth = RemoteAuthProvider(
    token_verifier=DaylightTokenVerifier(),
    authorization_servers=[BACKEND_PUBLIC_URL],
    base_url=BACKEND_PUBLIC_URL,
    scopes_supported=["daylight:read", "daylight:write"],
)
mcp = FastMCP(
    "Daylight",
    instructions="Manage the signed-in user's Daylight goals and steps.",
    website_url=FRONTEND_PUBLIC_URL,
    icons=[
        Icon(src=f"{BACKEND_PUBLIC_URL}/icon.png", mimeType="image/png", sizes=["180x180"]),
        Icon(src=f"{BACKEND_PUBLIC_URL}/icon.svg", mimeType="image/svg+xml", sizes=["any"]),
    ],
    auth=auth,
)

DESTRUCTIVE_TOOLS = {"delete_project", "delete_task", "delete_project_stage", "delete_subtask"}


def _identity(required_scope: str) -> str:
    token = get_access_token()
    if token is None or required_scope not in token.scopes or not token.subject:
        raise PermissionError(f"This action requires the {required_scope} permission.")
    return token.subject


def _register_tool(name: str, input_model: type):
    required_scope = "daylight:read" if name in READ_TOOLS else "daylight:write"

    def invoke(**arguments):
        owner_id = _identity(required_scope)
        with SessionLocal() as db:
            return run_action(db, owner_id, name, arguments)

    parameters = input_model.model_json_schema()
    mcp.add_tool(FunctionTool(
        name=name,
        description=TOOL_DESCRIPTIONS[name],
        parameters=parameters,
        annotations=ToolAnnotations(
            title=TOOL_DESCRIPTIONS[name],
            read_only_hint=name in READ_TOOLS,
            destructive_hint=name in DESTRUCTIVE_TOOLS,
            open_world_hint=False,
        ),
        fn=invoke,
    ))


for _tool_name, _input_model in TOOL_INPUTS.items():
    _register_tool(_tool_name, _input_model)
