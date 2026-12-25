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

**[See the project website](https://professorquantumuniverse.github.io/HQAstroCam/)**: a trip to the Moon and through the camera in 3D, plus all the guides.

![The full Moon, by Lorenzo Bay-Müller](assets/moon.jpg)

<p align="center"><sub>Photo: Lorenzo Bay-Müller. TAL-1 telescope with a DIY GoTo mount and the Raspberry Pi HQ Camera.</sub></p>

## 🚀 The Story

> **I spent WEEKS searching for usable software for the Raspberry Pi HQ Camera to use it as an Astrocam. I wanted something powerful like AstroDMx Capture but with a sleek, modern WebUI that works with the new camera stack. Since I couldn't find it, I built it.**

## What it does

- **Photos and sequences**: 100 µs to 200 s, 12.3 MP as JPEG and RAW (DNG); light, dark, flat and bias frames ready for stacking
- **Video**: 1080p at up to 50 fps, or up to 100 fps with a cropped sensor for lucky imaging
- **Focusing**: 2× to 8× zoom straight from the sensor, focus meter, histogram and reticle
- **Night vision**: the whole interface in red, including the live view
- **In the field**: its own Wi-Fi hotspot, works offline and on phones, no app and no cloud

![Live view with histogram and exposure controls](assets/main_ui.png)

| Night vision | On a phone |
| :---: | :---: |
| <img src="assets/night_vision.png" alt="The whole interface in red to protect dark adaptation" width="620"> | <img src="assets/mobile.png" alt="HQAstroCam on a phone" width="190"> |

<p align="center"><sub>Screenshots: demo mode, showing the Moon photo from above.</sub></p>

## 🚀 Quick Install

You need a Raspberry Pi 4 or 5 with Raspberry Pi OS (Bookworm or Trixie), the [HQ Camera](https://www.raspberrypi.com/products/raspberry-pi-high-quality-camera/) (IMX477), and a C/CS-mount lens or a telescope adapter.

```bash
sudo apt install -y git
git clone https://github.com/ProfessorQuantumUniverse/HQAstroCam.git
cd HQAstroCam
sudo bash install.sh
sudo reboot
```

Then open `http://<your-pi-ip>:8080`. Without a known network, the Pi opens the hotspot `HQAstroCam`: join it and open `http://10.42.0.1:8080`. The installer prints the password.

To update, run `git pull` and `sudo bash install.sh` again. Captures and settings are kept.

> [!WARNING]
> HQAstroCam has no login. Everyone in the same network can operate the camera, see the hotspot password and shut down the Pi. Use it in your own network and do not expose it to the internet.

## Guides

| | |
| :--- | :--- |
| [Install and connect](https://professorquantumuniverse.github.io/HQAstroCam/docs/) | Hardware, hotspot name and password, updates |
| [Your first night](https://professorquantumuniverse.github.io/HQAstroCam/docs/first-night.html) | From focusing to the finished stack |
| [Settings and shortcuts](https://professorquantumuniverse.github.io/HQAstroCam/docs/settings.html) | Presets, controls and keys |
| [Help and API](https://professorquantumuniverse.github.io/HQAstroCam/docs/help.html) | Troubleshooting, logs and scripting |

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
