# 🔭 HQAstroCam

<p align="center">
  <img src="assets/Banner_option2.png" alt="HQAstroCam: astrophotography with the Raspberry Pi HQ Camera" width="100%">
</p>

[![CI](https://github.com/ProfessorQuantumUniverse/HQAstroCam/actions/workflows/ci.yml/badge.svg)](https://github.com/ProfessorQuantumUniverse/HQAstroCam/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/ProfessorQuantumUniverse/HQAstroCam)](https://github.com/ProfessorQuantumUniverse/HQAstroCam/releases/latest)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.11+-yellow.svg)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/Platform-Raspberry%20Pi-red.svg)](https://www.raspberrypi.com/)

**Astrophotography software for the Raspberry Pi HQ Camera (IMX477), controlled from the browser on your phone or laptop.**

HQAstroCam turns a Raspberry Pi into a standalone astro camera. It takes long exposures, RAW (DNG) sequences for stacking and fast video for lucky imaging, and it opens its own Wi-Fi hotspot when you are out in the field. It is built on `picamera2` and `libcamera`, the current Raspberry Pi camera stack.

<!-- INSTALL BUTTONS START -->
<p align="center">
  <a href="#-quick-install"><img src="https://img.shields.io/badge/Install%20on-Raspberry%20Pi-C51A4A?style=for-the-badge&logo=raspberrypi&logoColor=white" alt="Install on Raspberry Pi" height="40"></a>
  <a href="https://github.com/ProfessorQuantumUniverse/HQAstroCam/releases/latest"><img src="https://img.shields.io/badge/Download-latest%20release-555555?style=for-the-badge&logo=github&logoColor=white" alt="Download the latest release" height="40"></a>
  <a href="https://professorquantumuniverse.github.io/HQAstroCam/"><img src="https://img.shields.io/badge/Visit-Website-1E3A8A?style=for-the-badge&logo=astro&logoColor=white" alt="Website" height="40"></a>
</p>
<!-- INSTALL BUTTONS END -->

![Live view with reticle, histogram and exposure controls](assets/main_ui.png)

<p align="center"><sub>Screenshots show the built-in demo mode with a simulated sky.</sub></p>

## 🚀 The Story

> **I spent WEEKS searching for usable software for the Raspberry Pi HQ Camera to use it as an Astrocam. I wanted something powerful like AstroDMx Capture but with a sleek, modern WebUI that works with the new camera stack. Since I couldn't find it, I built it.**

## Features

**Capture**
- Full manual control: exposure from 100 µs to 200 s, gain, white balance, noise reduction and more
- 12.3 MP photos as JPEG, plus RAW (DNG) from the same exposure
- Sequences of light, dark, flat and bias frames, named so that stacking software can sort them
- H.264 video at up to 50 fps in 1080p, or up to 100 fps with a cropped sensor for the Moon and planets
- Presets for deep sky, Milky Way, planets and lucky imaging, and your own

**Focus and framing**
- Live view of the full sensor, with 2× to 8× zoom read straight from the sensor
- Fast live view: brightens a short exposure instead of making you wait 30 s for every frame
- Focus meter, histogram and reticle

**In the field**
- Night vision mode that is really only red, including the live view and all dialogs
- Its own Wi-Fi hotspot when no known network is around
- Works offline and on phones; no app and no cloud
- Browse, download as ZIP and delete captures, and shut the Pi down safely

| Night vision | On a phone |
| :---: | :---: |
| <img src="assets/night_vision.png" alt="The whole interface in red to protect dark adaptation" width="620"> | <img src="assets/mobile.png" alt="HQAstroCam on a phone" width="190"> |

## 🛠️ Recommended Hardware

| Component | Recommendation |
| :--- | :--- |
| **Compute** | Raspberry Pi 4 or 5 (4 GB or more recommended) |
| **Camera** | [Raspberry Pi High Quality Camera](https://www.raspberrypi.com/products/raspberry-pi-high-quality-camera/) (IMX477) |
| **Lens** | C/CS-mount lens (for example 6 mm wide field or 16 mm telephoto), or a telescope with a C-mount adapter |
| **OS** | Raspberry Pi OS, Bookworm or Trixie (64-bit recommended) |

Other Raspberry Pi cameras that `picamera2` supports should work too: HQAstroCam reads the limits from the sensor. The HQ Camera is the one it is made for.

## 🚀 Quick Install

On the Raspberry Pi, or over SSH:

```bash
sudo apt install -y git
git clone https://github.com/ProfessorQuantumUniverse/HQAstroCam.git
cd HQAstroCam
sudo bash install.sh
sudo reboot
```

Then open `http://<your-pi-ip>:8080` in a browser.

To choose the hotspot name and password yourself, pass them to the installer:

```bash
sudo ASTROCAM_SSID="MySkyPi" ASTROCAM_HOTSPOT_PW="my_secure_password" bash install.sh
```

### Update

```bash
cd HQAstroCam
git pull
sudo bash install.sh
```

Your captures, settings and hotspot password are kept.

## Connecting

| Where | How |
| :--- | :--- |
| **At home** | Ethernet or your Wi-Fi: `http://<your-pi-ip>:8080` |
| **In the field** | Without a known network, the Pi opens the hotspot `HQAstroCam` after about half a minute. Join it and open `http://10.42.0.1:8080`. |

The installer prints the hotspot password at the end. It is also in `/etc/astrocam.conf` and in the app under **Connection**, where you can switch networks.

> [!WARNING]
> HQAstroCam has no login. Everyone in the same network can operate the camera, see the hotspot password and shut down the Pi. Use it in your own network and do not expose it to the internet.

## A first night

1. Pick **Moon & planets** or point at a bright star, zoom to 4× or 8× and turn on the **focus meter**. Turn the lens until the value stops rising.
2. Zoom back to 1×, choose **Deep sky** or **Milky Way** and frame your target.
3. Select **Sequence**, type **Light**, turn on **Save RAW** and start.
4. Put the cap on the lens and take 10 to 20 **Dark** frames with the same settings.
5. Open **Captures**, select everything and download the ZIP. Stack it with [Siril](https://siril.org/) or [DeepSkyStacker](https://github.com/deepskystacker/DSS).

Keyboard: <kbd>Space</kbd> shutter, <kbd>Z</kbd> zoom, <kbd>F</kbd> focus meter, <kbd>H</kbd> histogram, <kbd>R</kbd> reticle, <kbd>N</kbd> night vision, <kbd>G</kbd> captures.

## Troubleshooting

**The app says "Camera not available".** Check the ribbon cable, then run `rpicam-hello --list-cameras`. If no camera is listed, `/boot/firmware/config.txt` needs `camera_auto_detect=1` or `dtoverlay=imx477`, followed by a reboot.

**"Low voltage" appears at the top.** The power supply or USB cable is too weak, which leads to crashes during long sessions.

**Anything else.** The log usually tells:

```bash
journalctl -u astrocam -e
sudo systemctl restart astrocam
```

Captures are in `/var/lib/astrocam/captures`.

## Development

Without a Raspberry Pi, HQAstroCam starts in demo mode with a simulated sky. It needs Python 3.11 or newer and no build step.

```bash
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --timeout-graceful-shutdown 1
```

```bash
pytest
ruff check app tests && ruff format app tests
npx bats tests/test_install.sh   # Linux only
```

The camera driver is in `app/camera/real.py`, the demo camera in `app/camera/mock.py`, and the interface in `app/static`. The HTTP API is documented at `http://localhost:8000/docs` while the app runs.

## Contributing

Bug reports, ideas and pull requests are welcome. Reports from other cameras and Raspberry Pi models help most, because they cannot be tested automatically. Photos taken with HQAstroCam are welcome too!

## License

Distributed under the **GPL-3.0 License**. See [LICENSE](LICENSE).

---

<p align="center">Made with ❤️ and 🔭 for the Astrophotography Community by Lorenzo Bay-Müller</p>

<p align="center">
  <a href="https://ko-fi.com/professorquantumuniverse"><img src="https://ko-fi.com/img/githubbutton_sm.svg" alt="Support me on Ko-fi" height="30"></a>
</p>

### © Lorenzo Bay-Müller 2026 ⸻> any future year you currently might have!

<p align="center">
  <img src="assets/Banner_option1.png" alt="HQAstroCam banner" width="100%">
</p>
