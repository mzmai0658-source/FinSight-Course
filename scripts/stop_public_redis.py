"""Stop only the local Redis instance that owns the installation's config."""
import socket
from pathlib import Path
from public_database import ROOT, config

cfg, env = config()


def command(*args):
    args = [value.encode("utf8") for value in args]
    return b"*%d\r\n" % len(args) + b"".join(
        b"$%d\r\n" % len(value) + value + b"\r\n" for value in args
    )


with socket.create_connection(("127.0.0.1", cfg["ports"]["REDIS_PORT"]), timeout=10) as sock:
    with sock.makefile("rb") as stream:
        sock.sendall(command("AUTH", env["REDIS_PASSWORD"]))
        if stream.readline() != b"+OK\r\n":
            raise RuntimeError("Redis auth failed")
        sock.sendall(command("INFO", "server"))
        size = stream.readline()
        if not size.startswith(b"$") or not 0 < int(size[1:]) <= 65536:
            raise RuntimeError("Redis INFO unavailable")
        fields = stream.read(int(size[1:])).splitlines()
        # Windows INFO may include localized OS names. Decode only the ASCII installation path.
        config_path = next((line.split(b":", 1)[1] for line in fields if line.startswith(b"config_file:")), b"")
        stream.read(2)
        if Path(config_path.decode("ascii")).resolve() != (ROOT / ".local_runtime/redis.conf").resolve():
            raise RuntimeError("Unexpected Redis configuration")
        sock.sendall(command("SHUTDOWN", "SAVE"))
        try:
            if stream.readline():
                raise RuntimeError("Shutdown failed")
        except ConnectionResetError:
            # Windows can reset this connection after the final save.
            # The parent checks that all service ports have actually closed.
            pass
