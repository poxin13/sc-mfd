"""The game's telemetry schema, read straight out of StarCitizen.exe.

CIG doesn't publish the telemetry .proto files, but the game carries them as
serialized protobuf FileDescriptorProtos (the same trick sc_make_proto uses). Reading
them from the installed exe means the schema always matches the game build, so a
patch that adds or moves fields doesn't break the MFD.

The exe is only read from disk (never the running game's memory) and is closed again
straight away. The result is cached per exe size/date in telemetry_schema.json."""
import base64
import json
import logging
import mmap
import os

from .config import DATA

log = logging.getLogger("scmfd.scschema")

PACKAGE = "sc.game.telemetry.v1"
FILES = ("sc/game/telemetry/v1/types.proto", "sc/game/telemetry/v1/api.proto")  # dependency order
CACHE_PATH = DATA / "telemetry_schema.json"

# FileDescriptorProto field number -> wire type (10/11 may also be packed, wire type 2)
_FIELDS = {1: 2, 2: 2, 3: 2, 4: 2, 5: 2, 6: 2, 7: 2, 8: 2, 9: 2, 10: (0, 2), 11: (0, 2), 12: 2}


def _varint(buf, i):
    shift = value = 0
    while True:
        b = buf[i]
        i += 1
        value |= (b & 0x7F) << shift
        if not b & 0x80:
            return value, i
        shift += 7
        if shift > 63:
            raise ValueError("bad varint")


def _walk(buf, start):
    """End offset of the FileDescriptorProto starting at `start`. protoc writes fields in
    number order and syntax (12) last, so stop at anything out of order or after it."""
    i, last = start, 0
    while i < len(buf):
        try:
            tag, j = _varint(buf, i)
        except (ValueError, IndexError):
            break
        field, wt = tag >> 3, tag & 7
        allowed = _FIELDS.get(field)
        if allowed is None or field < last or wt not in (allowed if isinstance(allowed, tuple) else (allowed,)):
            break
        try:
            if wt == 2:
                n, k = _varint(buf, j)
                if k + n > len(buf) or n > 8_000_000:
                    break
                i = k + n
            else:
                _, i = _varint(buf, j)
        except (ValueError, IndexError):
            break
        last = field
        if field == 12:
            break
    return i


def extract(exe_path):
    """{file name: serialized FileDescriptorProto} found in the exe. Raises ValueError."""
    from google.protobuf import descriptor_pb2

    out = {}
    with open(exe_path, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as buf:
        for name in FILES:
            needle = b"\x0a" + bytes([len(name)]) + name.encode()
            pos = buf.find(needle)
            while pos != -1 and name not in out:
                blob = bytes(buf[pos:_walk(buf, pos)])
                fdp = descriptor_pb2.FileDescriptorProto()
                try:
                    fdp.ParseFromString(blob)
                    if fdp.name == name and fdp.package == PACKAGE and (fdp.message_type or fdp.service):
                        out[name] = blob
                except Exception:
                    pass
                pos = buf.find(needle, pos + 1)
    missing = [n for n in FILES if n not in out]
    if missing:
        raise ValueError(f"telemetry schema not found in {exe_path}: {missing}")
    return out


def load(exe_path=None):
    """Schema blobs for this game build: from the exe (cached), else the last cache. Returns
    (blobs, where_from). The app doesn't come with a copy, because it belongs to the game."""
    cache = {}
    try:
        cache = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    if exe_path and os.path.exists(exe_path):
        st = os.stat(exe_path)
        key = {"exe": exe_path, "size": st.st_size, "mtime": int(st.st_mtime)}
        if all(cache.get(k) == v for k, v in key.items()) and "files" in cache:
            return _decode(cache), "cache"
        try:
            blobs = extract(exe_path)
        except Exception as e:
            log.warning("could not read the schema from the game (%s); using a stored copy", e)
        else:
            log.info("read telemetry schema from %s", exe_path)
            try:
                CACHE_PATH.write_text(json.dumps({**key, "files": {n: base64.b64encode(b).decode() for n, b in blobs.items()}},
                                                 indent=1), encoding="utf-8")
            except OSError as e:         # it's been read, so it's used: it just isn't kept for next time
                log.warning("couldn't keep a copy of the telemetry schema: %s", e)
            return blobs, "game"
    if "files" in cache:
        return _decode(cache), "cache"
    raise ValueError("telemetry needs Star Citizen's own files, and they couldn't be read")


def _decode(d):
    return {n: base64.b64decode(b) for n, b in d["files"].items()}


def build(blobs):
    """(response class, request class, {method name: full path}) from the blobs."""
    from google.protobuf import descriptor_pool, message_factory

    pool = descriptor_pool.DescriptorPool()
    for name in FILES:
        pool.AddSerializedFile(blobs[name])
    svc = pool.FindServiceByName(f"{PACKAGE}.GameTelemetryService")
    methods = {m.name: f"/{svc.full_name}/{m.name}" for m in svc.methods}
    stream = svc.FindMethodByName("TelemetryStream")
    return (message_factory.GetMessageClass(stream.output_type),
            message_factory.GetMessageClass(stream.input_type), methods)
