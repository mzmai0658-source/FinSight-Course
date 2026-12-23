"""Local, authenticated positive receipts. Never cache a failed or incomplete check."""

from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path
from contextlib import contextmanager
import hashlib, hmac, os, time, sqlite3, json, secrets, threading

ROOT = Path(__file__).resolve().parents[3]
PATH = ROOT / "data/runtime/course/audit-v31"
STATS = ContextVar("source_cache_stats", default=None)
LOCK = threading.RLock()


@contextmanager
def measure(record):
    token = STATS.set(record)
    try:
        yield
    finally:
        STATS.reset(token)


@lru_cache(1)
def algorithm():
    from importlib.metadata import version

    h = hashlib.sha256(b"v3.1/pdf-source-proof/1")
    for p in [
        Path(__file__),
        Path(__file__).with_name("evidence.py"),
        Path(__file__).with_name("catalog.py"),
        Path(__file__).with_name("contracts.py"),
        *sorted((ROOT / "src/utils").glob("*.py")),
    ]:
        h.update(p.read_bytes())
    for package in ("pypdf", "pdfplumber", "pdfminer.six", "pymupdf"):
        h.update(version(package).encode())
    return h.hexdigest()


def encode(data):
    return json.dumps(
        data, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()


@lru_cache(2)
def secret(path):
    path.mkdir(parents=True, exist_ok=True)
    key = path / "local.key"
    if not key.exists():
        try:
            with key.open("xb") as stream:
                stream.write(secrets.token_bytes(32))
        except FileExistsError:
            pass
    value = key.read_bytes()
    if len(value) != 32:
        raise ValueError("Bad audit key")
    return value


def receipt(key, value):
    return hmac.digest(secret(PATH), key.encode() + b"\0" + value, "sha256")


@contextmanager
def database():
    secret(PATH)
    db = sqlite3.connect(PATH / "receipts.sqlite3", timeout=3)
    try:
        with db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS verified (identity TEXT PRIMARY KEY, proof BLOB NOT NULL, signature BLOB NOT NULL)"
            )
            yield db
    finally:
        db.close()


def bump(k, n=1):
    values = STATS.get()
    if values is not None:
        values[k] = round(values.get(k, 0) + n, 3)


def key_for(fact):
    return hashlib.sha256(
        encode(
            [
                algorithm(),
                fact.data_version,
                fact.id,
                fact.source.source_sha256,
                fact.model_dump(mode="json"),
            ]
        )
    ).hexdigest()


def lookup(key):
    with database() as db:
        row = db.execute(
            "SELECT proof,signature FROM verified WHERE identity=?", (key,)
        ).fetchone()
    if row and hmac.compare_digest(receipt(key, row[0]), row[1]):
        return json.loads(row[0])
    return None


def keep(key, proof):
    blob = encode(proof)
    with database() as db:
        db.execute(
            "INSERT OR REPLACE INTO verified VALUES(?,?,?)",
            (key, blob, receipt(key, blob)),
        )


def enabled(fact):
    return (
        os.getenv("COURSE_ENABLED", "").lower() == "true"
        and fact.status == "verified"
        and fact.source
        and fact.source.verification != "unverified"
        and len(fact.data_version) == 64
    )


def cached_text(fact, reader):
    if not enabled(fact):
        return reader(fact, None)
    key = None
    try:
        key = key_for(fact)
        proof = lookup(key)
        if proof and proof.get("quote"):
            bump("quote_hits")
            return proof["quote"]
    except (OSError, sqlite3.Error, ValueError, TypeError):
        proof = None
    result = reader(fact, None)
    if proof and result:
        try:
            keep(key, dict(**proof, quote=result))
        except (OSError, sqlite3.Error, ValueError, TypeError):
            bump("cache_errors")
    return result


def audited(fact, validate, resolve):
    if not enabled(fact):
        return validate(fact)
    start = time.perf_counter()
    path = resolve(fact.source)
    if path is None:
        return False
    before = path.stat()
    bump("identity_ms", (time.perf_counter() - start) * 1000)
    key = None
    try:
        key = key_for(fact)
        if lookup(key):
            bump("hits")
            return True
    except (OSError, sqlite3.Error, ValueError, TypeError):
        bump("cache_errors")
    bump("misses")
    start = time.perf_counter()
    with LOCK:
        ok = validate(fact)
    bump("parse_ms", (time.perf_counter() - start) * 1000)
    if not ok:
        return False
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        return False
    if key:
        try:
            proof = fact.source
            keep(
                key,
                dict(
                    page=proof.page,
                    table=proof.table,
                    column=proof.column,
                    row=proof.row,
                    scope=fact.scope,
                    sha=proof.source_sha256,
                    algorithm=algorithm(),
                ),
            )
        except (OSError, sqlite3.Error, ValueError, TypeError):
            bump("cache_errors")
    return True


def copy_verified(source, target):
    """Bind a checked proof to another immutable version only if all other fields are identical."""
    from .evidence import source_pdf

    if not enabled(target) or not enabled(source):
        return False
    if source.model_dump(exclude={"data_version"}) != target.model_dump(
        exclude={"data_version"}
    ):
        return False
    if not source_pdf(target.source):
        return False
    original = lookup(key_for(source))
    if not original:
        return False
    keep(key_for(target), original)
    return True
