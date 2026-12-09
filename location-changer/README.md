# iPhone Location Changer (Windows)

Change the GPS location your iPhone reports from a map page, for privacy.
It runs on your Windows PC and talks to the iPhone over USB. You can open the
map page on the PC or in Safari on the iPhone itself, as long as the phone is on the same Wi-Fi.

> Only use this on your own phone. Location-based games and some apps forbid
> fake locations and may ban accounts. Faking GPS doesn't hide your location
> from your carrier (cell towers) or from websites that use your IP address.

## One-time setup

1. **Install Python 3.10+** from python.org. In the installer, tick *Add python.exe to PATH*.
2. **Install Apple Devices** from the Microsoft Store (or iTunes). It provides the USB driver.
3. **Plug in the iPhone** with a cable, unlock it and tap **Trust**.
4. **Turn on Developer Mode** on the iPhone: Settings → Privacy & Security →
   Developer Mode → On, then restart the phone. If you don't see the option, run this
   once from this folder after step 5 has finished first-time setup:
   `.venv\Scripts\python -m pymobiledevice3 amfi reveal-developer-mode`
5. **Right-click `start.bat` → Run as administrator.** The first run installs
   everything (about a minute). Administrator rights are needed for the iOS 17+ tunnel.

## Everyday use

1. Plug in the iPhone and run `start.bat` as administrator.
2. The window prints two links that include a private key. Open:
   - the **"On this PC"** link in a browser on the PC, or
   - the **"On your phone"** link in Safari on the iPhone (same Wi-Fi). You can then
     use Share → *Add to Home Screen* to get an app icon.
3. Tap the map (or search a place) → **Teleport here**.
4. **Move** walks, bikes or drives the location smoothly to the chosen spot.
5. **☆ Save spot** keeps favorites. Long-press or right-click a favorite to delete it.
6. **Use real location** turns faking off.

Keep the key private: anyone with the link on your network can move your location.
To make a new key, delete `config.json` and restart.

## How long the fake location lasts

| iOS version | What happens when you unplug / close the app |
|---|---|
| 16 and older | The fake location **stays** until you press *Use real location* or restart the phone. |
| 17 and newer | iOS drops the fake location when the PC connection ends. Keep the cable plugged in (the app re-applies it automatically if the connection blips). |

## Troubleshooting

- **"No iPhone found"**: check the cable, unlock the phone, tap Trust, and make sure Apple Devices/iTunes is installed.
- **iOS 17+ "no tunnel is running"**: the *iPhone tunnel* window that `start.bat` opens must stay open, and start.bat must run as administrator.
- **Developer disk image errors**: the app downloads and mounts it automatically, so the PC needs internet the first time.
- **Phone link doesn't open**: the phone and PC must be on the same Wi-Fi, and Windows Firewall must allow Python on private networks.

Built on [pymobiledevice3](https://github.com/doronz88/pymobiledevice3) and [Leaflet](https://leafletjs.com) with OpenStreetMap.
