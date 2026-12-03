"""Client for Star Citizen's local telemetry stream (gRPC on 127.0.0.1:2942).

The game serves sc.game.telemetry.v1.GameTelemetryService/TelemetryStream when it
is started with telemetry enabled (4.10 LIVE: user environment variable
GRPC_CLIENT_SERVER_ENABLED=true). This only ever calls that read-only stream. The
message layout comes from the game exe itself (scschema), so it follows patches.

Each response carries one or more "frames" (vehicle, weapons, actor, events, ...).
The latest of each kind is kept; events are appended to a short list."""
import logging
import os
import threading
import time
from collections import deque

from . import gamelog, scschema

log = logging.getLogger("scmfd.telemetry")

FRAMES = ("vehicle", "weapons", "actor", "force_feedback", "turret")
STALE_S = 5.0          # no frame for this long = not live
STALL_S = 15.0         # no frame for this long = drop the stream and reconnect
RETRY_S = 3.0
SCHEMA_RETRY_S = 300.0  # after the game's message format couldn't be read: how long before its file is searched again


class GameTelemetry:
    def __init__(self, address="127.0.0.1:2942"):
        self.address = address
        self.connected = False       # stream is open
        self.status = "WAITING FOR GAME"
        self.schema_from = None
        self.last_frame = 0.0
        self.frames_seen = 0
        self.events = deque(maxlen=20)   # (epoch, event type name)
        self._frames = {}
        self._lock = threading.Lock()
        self._classes = None
        self._exe = None
        self._channel = None
        self._schema_failed = None   # ((the game's exe, its size, its date), when) its format couldn't be read

    # ---- public ---------------------------------------------------------------
    def start(self):
        threading.Thread(target=self._run, name="telemetry", daemon=True).start()

    @property
    def live(self):
        return self.connected and time.time() - self.last_frame < STALE_S

    def frame(self, kind, max_age=STALE_S):
        """Latest message of this kind ('vehicle', 'actor', ...), or None if there is
        none or it's older than max_age (the game stops sending vehicle frames when you
        leave the ship, so an old one means you're no longer in it)."""
        with self._lock:
            got = self._frames.get(kind)
        if got is None or time.time() - got[1] > max_age:
            return None
        return got[0]

    # ---- connection -------------------------------------------------------------
    def _run(self):
        while True:
            try:
                self._session()
            except Exception as e:  # never let the thread die
                log.exception("telemetry: %s", e)
            self.connected = False
            time.sleep(RETRY_S)

    def _session(self):
        import grpc

        exe = gamelog.running_sc_exe()
        if exe is None:
            self.status = "WAITING FOR GAME"
            return
        if (self._classes is None or exe != self._exe) and not self._read_schema(exe):
            self.status = "CAN'T READ GAME FILES"
            return
        resp_cls, req_cls, methods = self._classes
        channel = grpc.insecure_channel(self.address, options=[("grpc.enable_http_proxy", 0)])
        self._channel = channel
        try:
            stream = channel.unary_stream(methods["TelemetryStream"], request_serializer=req_cls.SerializeToString,
                                          response_deserializer=resp_cls.FromString)
            call = stream(req_cls())
            self._watch(call)
            for resp in call:
                if not self.connected:
                    self.connected = True
                    self.status = "LIVE"
                    log.info("telemetry stream connected (%s, schema from %s)", self.address, self.schema_from)
                self._merge(resp)
            self.status = "STREAM ENDED"
        except grpc.RpcError as e:
            code = e.code() if hasattr(e, "code") else None
            if code == grpc.StatusCode.CANCELLED:
                self.status = "NO DATA - RECONNECTING"
                log.info("telemetry stream sent nothing for %.0f s - reconnecting", STALL_S)
            elif code == grpc.StatusCode.UNAVAILABLE:
                # game running but no server: telemetry not enabled, or still loading
                self.status = "TELEMETRY OFF IN GAME"
            else:
                self.status = f"ERROR {code.name if code else ''}".strip()
                log.warning("telemetry stream: %s", e)
        finally:
            if self.connected:
                log.info("telemetry stream closed")
            channel.close()
            self._channel = None

    def _read_schema(self, exe):
        """Get the message format from this game's files. False if it can't be read. Searching the game's file is slow,
        so after a failure it's only tried again once the file has changed (the game was updated), or now and then."""
        try:
            st = os.stat(exe)
            stamp = (exe, st.st_size, st.st_mtime_ns)
        except OSError:
            stamp = (exe, None, None)
        failed = self._schema_failed
        if failed is not None and failed[0] == stamp and time.monotonic() - failed[1] < SCHEMA_RETRY_S:
            return False
        try:
            blobs, self.schema_from = scschema.load(exe)
            self._classes, self._exe = scschema.build(blobs), exe
            self._schema_failed = None
            return True
        except Exception as e:
            self._classes, self._schema_failed = None, (stamp, time.monotonic())
            log.error("telemetry: the game's message format couldn't be read from %s (%s: %s), so there's no ship data. "
                      "It's tried again when the game is updated, and every %d minutes", exe, type(e).__name__, e,
                      SCHEMA_RETRY_S // 60)
            return False

    def _watch(self, call):
        """Cancel a stream that goes quiet. A connection made while the game is still
        loading can be accepted but never get data, so drop it and connect again."""
        started = time.time()

        def watchdog():
            while call.is_active():
                quiet_since = max(started, self.last_frame)
                if time.time() - quiet_since > STALL_S:
                    call.cancel()
                    return
                time.sleep(1.0)

        threading.Thread(target=watchdog, name="telemetry-watchdog", daemon=True).start()

    def _merge(self, resp):
        now = time.time()
        with self._lock:
            for kind in FRAMES:
                if resp.HasField(kind):
                    self._frames[kind] = (getattr(resp, kind), now)
            if resp.HasField("events"):
                for ev in resp.events.events:
                    name = type(ev).DESCRIPTOR.fields_by_name["type"].enum_type.values_by_number.get(ev.type)
                    self.events.append((now, name.name.replace("GAME_EVENT_TYPE_", "") if name else str(ev.type)))
        self.last_frame = now
        self.frames_seen += 1


def enum_name(msg, field):
    """Short name of an enum field, e.g. 'DEPLOYED' for VEHICLE_COMPONENT_DEPLOYMENT_STATE_DEPLOYED."""
    fd = msg.DESCRIPTOR.fields_by_name[field]
    v = fd.enum_type.values_by_number.get(getattr(msg, field))
    if v is None:
        return "UNSPECIFIED"
    prefix = "_".join(w.upper() for w in _split_camel(fd.enum_type.name)) + "_"
    return v.name[len(prefix):] if v.name.startswith(prefix) else v.name


def _split_camel(name):
    out, cur = [], ""
    for ch in name:
        if ch.isupper() and cur:
            out.append(cur)
            cur = ch
        else:
            cur += ch
    return out + [cur]
