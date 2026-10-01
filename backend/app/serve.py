"""Run the planner for you and your friends at once: one process, one database.

    uv run python -m app.serve                     # just you, at http://127.0.0.1:8000
    uv run python -m app.serve --public-port 8001  # plus the friends' site on 8001

The owner's address works like local mode always has: no key, your own profile. The public
port is the friends' site (hosted mode: a private key per visitor, rate limits); only the
tunnel should point at it. Which address a request came in on is the only thing that
decides this, so nothing a visitor sends can make them the owner.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
import signal
import socket
import sys

import uvicorn

OWNER, PUBLIC = "local", "hosted"


class Tagged:
    """Marks every request with the mode of the address it arrived on."""

    def __init__(self, app, mode: str):
        self.app = app
        self.mode = mode

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            scope["pp_mode"] = self.mode
        await self.app(scope, receive, send)


class _Server(uvicorn.Server):
    # Two servers share one process; Ctrl+C is handled once, below, for both.
    @contextlib.contextmanager
    def capture_signals(self):
        yield


def listen(hosts: list[str], port: int) -> list[socket.socket]:
    """Bound sockets for several addresses at once, e.g. 0.0.0.0 and :: in a container (Docker
    forwards over IPv4, Fly's private network uses IPv6). An address that can't be bound here
    (no IPv6, say) is skipped as long as another one works."""
    socks, errors = [], []
    for host in hosts:
        family = socket.AF_INET6 if ":" in host else socket.AF_INET
        sock = socket.socket(family, socket.SOCK_STREAM)
        try:
            if family == socket.AF_INET6:
                sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            if sys.platform != "win32":  # on Windows this would let others share the port
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((host, port))
        except OSError as exc:
            sock.close()
            errors.append(f"{host}: {exc}")
            continue
        socks.append(sock)
    if not socks:
        raise OSError(f"Can't listen on port {port}: {'; '.join(errors)}")
    return socks


def _server(app, mode: str, hosts: list[str], port: int, **options) -> tuple[_Server, dict]:
    """A server for one address (uvicorn binds it) or several (we bind them)."""
    if len(hosts) == 1:
        config = uvicorn.Config(Tagged(app, mode), host=hosts[0], port=port, **options)
        return _Server(config), {}
    config = uvicorn.Config(Tagged(app, mode), **options)
    return _Server(config), {"sockets": listen(hosts, port)}


async def serve(app, host: str, owner_port: int, public_port: int | None) -> None:
    hosts = [h.strip() for h in host.split(",") if h.strip()]
    owner, owner_bind = _server(app, OWNER, hosts, owner_port, server_header=False)
    servers = [owner]

    def stop(*_):
        for s in servers:
            s.should_exit = True

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)

    tasks = [asyncio.create_task(owner.serve(**owner_bind))]
    # The friends' address opens only once startup (game data, database) is done.
    while not owner.started and not tasks[0].done():
        await asyncio.sleep(0.05)
    if public_port and owner.started:
        public, public_bind = _server(
            app,
            PUBLIC,
            hosts,
            public_port,
            lifespan="off",  # the owner's server already runs startup and shutdown
            server_header=False,
        )
        servers.append(public)
        tasks.append(asyncio.create_task(public.serve(**public_bind)))
    done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    stop()  # if either stops, stop both
    await asyncio.gather(*tasks, return_exceptions=True)
    for task in done:
        task.result()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default="127.0.0.1", help="one address, or several: 0.0.0.0,::")
    parser.add_argument("--owner-port", type=int, default=8000)
    parser.add_argument("--public-port", type=int, default=None)
    args = parser.parse_args()

    # The app's own messages (login steps, syncs) in the log, next to uvicorn's. Secrets are
    # kept out by the redaction filter installed at startup.
    logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(name)s: %(message)s")
    from app.main import app

    asyncio.run(serve(app, args.host, args.owner_port, args.public_port))


if __name__ == "__main__":
    main()
