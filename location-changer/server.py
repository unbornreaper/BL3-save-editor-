"""iPhone Location Changer: a small web server that sets a simulated GPS location
on a connected iPhone, controlled from a map page you can open on your phone.

Run start.bat (Windows, as Administrator) instead of this file directly.
"""
import asyncio
import contextlib
import json
import math
import secrets
import socket
import sys
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from pymobiledevice3.lockdown import create_using_usbmux
from pymobiledevice3.services.dvt.instruments.dvt_provider import DvtProvider
from pymobiledevice3.services.dvt.instruments.location_simulation import LocationSimulation
from pymobiledevice3.services.mobile_image_mounter import auto_mount
from pymobiledevice3.services.simulate_location import DtSimulateLocation
from pymobiledevice3.tunneld.api import get_tunneld_devices

HERE = Path(__file__).parent
CONFIG = HERE / "config.json"
PORT = 8787
EARTH_R = 6371000.0


def load_config() -> dict:
    cfg = json.loads(CONFIG.read_text()) if CONFIG.exists() else {}
    if "key" not in cfg:
        cfg["key"] = secrets.token_urlsafe(9)
        CONFIG.write_text(json.dumps(cfg, indent=2))
    return cfg


def distance_m(a, b) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * EARTH_R * math.asin(math.sqrt(h))


def friendly(e: Exception) -> str:
    text = str(e) or e.__class__.__name__
    if "usbmux" in text.lower() or "NoDeviceConnected" in e.__class__.__name__:
        return ("No iPhone found. Plug it in with a USB cable, unlock it, tap Trust, and make sure "
                "Apple Devices (or iTunes) is installed on the PC.")
    if "DeveloperMode" in e.__class__.__name__ or "developer mode" in text.lower():
        return "Turn on Developer Mode on the iPhone (Settings > Privacy & Security > Developer Mode)."
    return text


class Device:
    """Holds the connection to the iPhone and the location we want it to report."""

    def __init__(self):
        self.lock = asyncio.Lock()
        self.stack: contextlib.AsyncExitStack | None = None
        self.sim = None          # object with async set(lat, lon) / clear()
        self.mode = None         # "ios17+" or "ios16-"
        self.name = None
        self.target = None       # (lat, lon) we want, or None for real location
        self.current = None      # last location actually sent
        self.walk_task: asyncio.Task | None = None
        self.error = None

    async def _disconnect(self):
        if self.stack:
            with contextlib.suppress(Exception):
                await self.stack.aclose()
        self.stack = self.sim = self.mode = self.name = None

    async def _connect(self):
        if self.sim:
            return
        stack = contextlib.AsyncExitStack()
        try:
            # iOS 17 and newer: reach the phone through tunneld (started by start.bat).
            rsds = []
            with contextlib.suppress(Exception):
                rsds = await get_tunneld_devices()
            if rsds:
                rsd = rsds[0]
                for extra in rsds[1:]:
                    with contextlib.suppress(Exception):
                        await extra.close()
                stack.push_async_callback(rsd.close)
                with contextlib.suppress(Exception):
                    await auto_mount(rsd)
                dvt = await stack.enter_async_context(DvtProvider(rsd))
                self.sim = await stack.enter_async_context(LocationSimulation(dvt))
                self.mode, self.name = "ios17+", f"iPhone (iOS {rsd.product_version})"
            else:
                # iOS 16 and older: plain USB connection.
                lockdown = await create_using_usbmux()
                major = int(str(lockdown.product_version).split(".")[0])
                if major >= 17:
                    raise RuntimeError(
                        "iPhone is on iOS 17+, but no tunnel is running. Start the app with "
                        "start.bat as Administrator so the tunnel can start."
                    )
                with contextlib.suppress(Exception):
                    await auto_mount(lockdown)
                self.sim = DtSimulateLocation(lockdown)
                self.mode, self.name = "ios16-", f"iPhone (iOS {lockdown.product_version})"
            self.stack, self.error = stack, None
        except Exception:
            await stack.aclose()
            self.sim = None
            raise

    async def _send(self, lat, lon):
        for attempt in (1, 2):
            try:
                await self._connect()
                await self.sim.set(lat, lon)
                self.current, self.error = (lat, lon), None
                return
            except Exception as e:  # connection dropped: reconnect once
                await self._disconnect()
                self.error = friendly(e)
                if attempt == 2:
                    raise HTTPException(503, f"Could not reach the iPhone: {self.error}")

    def _stop_walk(self):
        if self.walk_task and not self.walk_task.done():
            self.walk_task.cancel()
        self.walk_task = None

    async def teleport(self, lat, lon):
        self._stop_walk()
        async with self.lock:
            self.target = (lat, lon)
            await self._send(lat, lon)

    async def walk(self, lat, lon, speed_ms):
        self._stop_walk()
        if self.current is None:
            raise HTTPException(400, "Set a starting location first (tap the map), then walk.")
        start, end = self.current, (lat, lon)
        self.target = end
        total = distance_m(start, end)
        steps = max(1, int(total / speed_ms))  # one update per second

        async def run():
            for i in range(1, steps + 1):
                f = i / steps
                p = (start[0] + (end[0] - start[0]) * f, start[1] + (end[1] - start[1]) * f)
                async with self.lock:
                    await self._send(*p)
                await asyncio.sleep(1)

        self.walk_task = asyncio.create_task(run())
        return {"meters": round(total), "seconds": steps}

    async def reset(self):
        self._stop_walk()
        async with self.lock:
            self.target = self.current = None
            try:
                await self._connect()
                await self.sim.clear()
            except Exception as e:
                await self._disconnect()
                raise HTTPException(503, f"Could not reach the iPhone: {friendly(e)}")

    async def watchdog(self):
        """iOS 17+ drops the fake location when the connection closes, so keep
        re-applying the wanted location after a reconnect."""
        while True:
            await asyncio.sleep(10)
            if self.target and not (self.walk_task and not self.walk_task.done()):
                if self.mode == "ios16-":
                    continue  # iOS 16 and older keep the location on their own
                async with self.lock:
                    with contextlib.suppress(Exception):
                        await self._send(*(self.current or self.target))

    def status(self):
        return {
            "connected": self.sim is not None,
            "device": self.name,
            "mode": self.mode,
            "location": self.current,
            "walking": bool(self.walk_task and not self.walk_task.done()),
            "error": self.error,
        }


cfg = load_config()
device = Device()


@contextlib.asynccontextmanager
async def lifespan(_app):
    task = asyncio.create_task(device.watchdog())
    yield
    task.cancel()


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)


@app.middleware("http")
async def check_key(request: Request, call_next):
    if request.url.path.startswith("/api/"):
        if not secrets.compare_digest(request.headers.get("x-key", ""), cfg["key"]):
            return JSONResponse({"detail": "Wrong or missing access key"}, status_code=401)
    return await call_next(request)


app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")


@app.get("/")
async def index():
    return FileResponse(HERE / "static" / "index.html")


def coords(body: dict):
    try:
        lat, lon = float(body["lat"]), float(body["lon"])
    except (KeyError, TypeError, ValueError):
        raise HTTPException(400, "lat and lon are required numbers")
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise HTTPException(400, "Coordinates out of range")
    return lat, lon


@app.get("/api/status")
async def status():
    if device.sim is None and device.lock.locked() is False:
        async with device.lock:
            with contextlib.suppress(Exception):
                await device._connect()
    return device.status()


@app.post("/api/teleport")
async def teleport(body: dict):
    await device.teleport(*coords(body))
    return device.status()


@app.post("/api/walk")
async def walk(body: dict):
    speed = float(body.get("speed", 1.4))
    if not 0.2 <= speed <= 60:
        raise HTTPException(400, "Speed must be between 0.2 and 60 m/s")
    info = await device.walk(*coords(body), speed)
    return {**device.status(), **info}


@app.post("/api/reset")
async def reset():
    await device.reset()
    return device.status()


def lan_ip() -> str:
    with contextlib.suppress(Exception):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        return ip
    return "127.0.0.1"


if __name__ == "__main__":
    host = "0.0.0.0" if "--local-only" not in sys.argv else "127.0.0.1"
    print("\n  iPhone Location Changer is running.")
    print(f"  On this PC:        http://127.0.0.1:{PORT}/?key={cfg['key']}")
    if host == "0.0.0.0":
        print(f"  On your phone:     http://{lan_ip()}:{PORT}/?key={cfg['key']}")
    print("  Keep the key private: anyone with the link can move your location.\n")
    uvicorn.run(app, host=host, port=PORT, log_level="warning")
