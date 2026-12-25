# Changelog

## 3.0.0

A rewrite of the camera control and the web interface.

### New
- Sequences of light, dark, flat and bias frames with progress, pause and cancel
- Zoom from the sensor, focus meter, histogram and reticle for the live view
- Fast live view: the preview stays usable while a long exposure is set
- The live view keeps running while a video is recorded
- Videos can stop by themselves after a set time, and record at up to 100 fps
- Your own presets; settings survive a restart
- Captures with thumbnails, viewer, multiple selection and ZIP download
- Leave the hotspot, shut down and restart from the interface; warning about low voltage
- New interface that works on phones, and a night vision mode without any white, green or blue light

### Fixed
- Photos ignored the chosen exposure and gain and used automatic exposure
- The live view and videos were limited to 1/30 s whatever was set
- Taking a photo during a recording overwrote the video. It is now refused.
- The frame rate setting for videos had no effect
- RAW and JPEG came from two different exposures
- The live view showed a different field of view than the photos
- The whole server froze during long exposures
- Wi-Fi and hotspot functions lacked the permission to change anything
- Wi-Fi names containing a colon and networks without a password did not work
- A wrong Wi-Fi password while using the hotspot locked you out
- The hotspot often did not start after booting without a known network
- The installer hung at step 7/7
- Installing again replaced the hotspot password
- Every refresh of the file list added another download of each file
- A camera that could not be opened silently led to simulated pictures. The app now says so.

### Changed
- Python 3.11 or newer is required (Raspberry Pi OS Bookworm or Trixie)
- `POST /api/capture` returns at once; follow the progress with `GET /api/status`. Other API routes changed too, see `/docs`.
- Fewer dependencies and system packages, so that the installation is quicker
- Requests from other websites are refused
