"""TEST-ONLY stand-in for the FastAPI layer, for machines without FastAPI (stdlib and Pydantic).

It loads the real mailflow/api/routes.py and schemas.py with FastAPI's decorators replaced, and
serves them over HTTP against the real MailFlowService with an in-memory repository.
What it does NOT prove: FastAPI behaviour, mailflow/api/app.py and deps.py, the SQLAlchemy
repository, database persistence, or OpenAPI generation. Never use it to run MailFlow.
"""

from __future__ import annotations

import inspect
import json
import re
import sys
import threading
import types
import typing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from pydantic import BaseModel, TypeAdapter  # noqa: E402
from pydantic import ValidationError as SchemaError  # noqa: E402
from pydantic_core import to_jsonable_python  # noqa: E402


class _Depends:
    def __init__(self, target=None):
        self.target = target


class _Body:
    pass


class _Router:
    def __init__(self, prefix=""):
        self.prefix, self.routes = prefix, []

    def _add(self, method):
        def declare(path, status_code=200, **_):
            def keep(func):
                pattern = re.sub(r"\{(\w+)\}", r"(?P<\1>[^/]+)", self.prefix + path)
                self.routes.append((method, re.compile(f"^{pattern}$"), func, status_code))
                return func

            return keep

        return declare

    def __getattr__(self, name):
        if name in ("get", "post", "patch"):
            return self._add(name.upper())
        raise AttributeError(name)


def principal_marker():
    pass


def service_marker():
    pass


def load_routes():
    fastapi = types.ModuleType("fastapi")
    fastapi.APIRouter, fastapi.Depends = _Router, _Depends
    fastapi.Body = lambda *a, **k: _Body()
    deps = types.ModuleType("mailflow.api.deps")
    deps.get_principal, deps.get_service = principal_marker, service_marker
    sys.modules.update({"fastapi": fastapi, "mailflow.api.deps": deps})
    # Import the package modules without executing api/__init__ side effects beyond its docstring.
    from mailflow.api import routes

    return routes.router.routes


def build(keys: dict[str, str], origin: str):
    """`keys` maps plain test key -> role."""
    routes = load_routes()
    from mailflow import __version__
    from mailflow.core.config import Settings, build_service
    from mailflow.core.errors import MailFlowError
    from mailflow.core.repository import InMemoryRepository
    from mailflow.core.security import authenticate, hash_key

    table = {hash_key(k): {"name": f"e2e-{r}", "role": r} for k, r in keys.items()}
    service = build_service(InMemoryRepository(), Settings(env={}))
    lock = threading.Lock()

    def call(func, params, query, body, api_key):
        hints = typing.get_type_hints(func)
        kwargs = {}
        for name, parameter in inspect.signature(func).parameters.items():
            default, hint = parameter.default, hints.get(name)
            if isinstance(default, _Depends):
                kwargs[name] = (
                    authenticate(api_key, table) if default.target is principal_marker else service
                )
            elif isinstance(default, _Body):
                kwargs[name] = body
            elif inspect.isclass(hint) and issubclass(hint, BaseModel):
                kwargs[name] = hint.model_validate_json(body or b"{}")
            elif name in params:
                kwargs[name] = unquote(params[name])
            elif name in query:
                kwargs[name] = TypeAdapter(hint).validate_python(query[name])
        # Resolve authentication first, as FastAPI dependencies do.
        return func(**kwargs)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status, payload):
            data = json.dumps(to_jsonable_python(payload)).encode()
            self.send_response(status)
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH")
            self.send_header("Access-Control-Allow-Headers", "X-API-Key, Content-Type")
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_OPTIONS(self):
            self.reply(200, {})

        def handle_api(self):
            url = urlsplit(self.path)
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if url.path == "/health":
                return self.reply(200, {"status": "ok", "version": __version__})
            for method, pattern, func, status in routes:
                match = pattern.match(url.path)
                if method != self.command or not match:
                    continue
                with lock:
                    try:
                        key = self.headers.get("X-API-Key", "")
                        authenticate(key, table)
                        result = call(
                            func, match.groupdict(), dict(parse_qsl(url.query)), body, key
                        )
                        return self.reply(status, result)
                    except MailFlowError as exc:
                        return self.reply(
                            exc.status, {"error": type(exc).__name__, "detail": str(exc)}
                        )
                    except SchemaError as exc:
                        return self.reply(422, {"detail": exc.errors(include_context=False)})
            return self.reply(404, {"detail": "Not Found"})

        do_GET = do_POST = do_PATCH = handle_api

    return Handler, service


def serve(handler, port: int) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
