#!/usr/bin/env bash
# =============================================================================
# HQAstroCam – Installation Script
# Tested on Debian 13 (Trixie) / Raspberry Pi OS (Bookworm/Trixie) with
# the new libcamera-based camera stack (picamera2).
# Run as root: sudo bash install.sh
# =============================================================================
set -euo pipefail

# INSTALL_ROOT: prefix for all absolute paths.
# Leave empty for a real installation; set to a temp dir for testing.
INSTALL_ROOT="${INSTALL_ROOT:-}"

APP_DIR=${INSTALL_ROOT}/opt/astrocam
DATA_DIR=${INSTALL_ROOT}/var/lib/astrocam/captures
SERVICE_FILE=${INSTALL_ROOT}/etc/systemd/system/astrocam.service
ASTROCAM_USER=astrocam
PORT=8080
CONF_FILE=${INSTALL_ROOT}/etc/astrocam.conf
HOTSPOT_SCRIPT=${INSTALL_ROOT}/usr/local/sbin/astrocam-hotspot

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# Running the installer again updates the app; settings from the environment win, then
# the ones from the previous installation.
saved() { [[ -f $CONF_FILE ]] && sed -n "s/^$1=//p" "$CONF_FILE" | head -n 1 || true; }
# Read only as root: the file is not readable for anyone else.
if [[ -r $CONF_FILE ]]; then
  ASTROCAM_SSID="${ASTROCAM_SSID:-$(saved ASTROCAM_SSID)}"
  ASTROCAM_HOTSPOT_PW="${ASTROCAM_HOTSPOT_PW:-$(saved ASTROCAM_HOTSPOT_PW)}"
  ASTROCAM_WIFI_IF="${ASTROCAM_WIFI_IF:-$(saved ASTROCAM_WIFI_IF)}"
fi
if [[ -n "${ASTROCAM_HOTSPOT_PW:-}" && ${#ASTROCAM_HOTSPOT_PW} -lt 8 ]]; then
  echo "ERROR: ASTROCAM_HOTSPOT_PW needs at least 8 characters (WPA2 requirement)"
  exit 1
fi

# Generate a random hotspot password if there is none yet
if [[ -z "${ASTROCAM_HOTSPOT_PW:-}" ]]; then
  # set +o pipefail inside the subshell so that tr's SIGPIPE (exit 141) –
  # caused by head closing the read end of the pipe after 16 bytes – is
  # treated as expected EOF rather than a script-aborting error.
  ASTROCAM_HOTSPOT_PW="$(set +o pipefail; tr -dc 'A-Za-z0-9' < /dev/urandom | head -c 16)"
fi
export ASTROCAM_HOTSPOT_PW

echo "============================================"
echo " HQAstroCam Installation"
echo "============================================"

# ── Root check ────────────────────────────────────────────────────────────────
# Set INSTALL_SKIP_ROOT_CHECK=1 to bypass this check (for automated testing).
if [[ $EUID -ne 0 ]] && [[ -z "${INSTALL_SKIP_ROOT_CHECK:-}" ]]; then
  echo "ERROR: This script must be run as root (sudo bash install.sh)"
  exit 1
fi

# ── System packages ───────────────────────────────────────────────────────────
echo "[1/7] Installing system packages…"
apt-get update -qq
apt-get install -y --no-install-recommends \
  python3 python3-pip python3-venv \
  python3-picamera2 \
  rpicam-apps-lite \
  ffmpeg \
  network-manager \
  iproute2 \
  sudo \
  rsync

# ── User & directories ────────────────────────────────────────────────────────
echo "[2/7] Creating user and directories…"
id -u "$ASTROCAM_USER" &>/dev/null || useradd -r -s /bin/false -G video,dialout "$ASTROCAM_USER"
# Exactly the root commands the web interface needs: network, shutdown and restart.
# !syslog keeps Wi-Fi passwords, which are nmcli arguments, out of the system log.
rm -f "${INSTALL_ROOT}/etc/sudoers.d/astrocam-network"
cat > "${INSTALL_ROOT}/etc/sudoers.d/astrocam-network" << 'EOF'
Defaults:astrocam !syslog
astrocam ALL=(root) NOPASSWD: /usr/bin/nmcli
astrocam ALL=(root) NOPASSWD: /usr/bin/systemctl poweroff, /usr/bin/systemctl reboot
EOF
chmod 440 "${INSTALL_ROOT}/etc/sudoers.d/astrocam-network"

install -d -o "$ASTROCAM_USER" -g "$ASTROCAM_USER" -m 755 "$APP_DIR"
install -d -o "$ASTROCAM_USER" -g "$ASTROCAM_USER" -m 755 "$DATA_DIR"

# ── Copy application ──────────────────────────────────────────────────────────
echo "[3/7] Copying application files…"
rsync -a --delete \
  --exclude '.git' \
  --exclude '__pycache__' \
  --exclude '*.pyc' \
  --exclude '/venv' \
  --exclude '/assets' \
  --exclude '/captures' \
  --exclude '/tests' \
  "$SCRIPT_DIR/" "$APP_DIR/"
chown -R "$ASTROCAM_USER:$ASTROCAM_USER" "$APP_DIR"

# ── Python virtual environment ────────────────────────────────────────────────
echo "[4/7] Setting up Python virtual environment…"
python3 -m venv --system-site-packages "$APP_DIR/venv"
# system-site-packages lets us use apt-installed picamera2 + libcamera bindings
"$APP_DIR/venv/bin/pip" install --upgrade pip || {
  echo "ERROR: Failed to upgrade pip"
  exit 1
}
"$APP_DIR/venv/bin/pip" install -r "$APP_DIR/requirements.txt" || {
  echo "ERROR: Failed to install Python dependencies"
  echo "Check the internet connection. Python 3.11 or newer is required (Raspberry Pi OS Bookworm)."
  exit 1
}
chown -R "$ASTROCAM_USER:$ASTROCAM_USER" "$APP_DIR/venv"

# ── Enable camera in config.txt ───────────────────────────────────────────────
echo "[5/7] Enabling camera interface…"
CONFIG_FILE="${INSTALL_ROOT}/boot/firmware/config.txt"
[[ -f $CONFIG_FILE ]] || CONFIG_FILE="${INSTALL_ROOT}/boot/config.txt"
if [[ -f $CONFIG_FILE ]]; then
  if ! grep -q "^camera_auto_detect=1" "$CONFIG_FILE" && \
     ! grep -q "^dtoverlay=imx477" "$CONFIG_FILE"; then
    {
      echo ""
      echo "# HQAstroCam – Raspberry Pi HQ Camera (IMX477)"
      echo "camera_auto_detect=1"
      echo "dtoverlay=imx477"
    } >> "$CONFIG_FILE"
    echo "  ✓ Added camera overlay to $CONFIG_FILE"
  else
    echo "  ✓ Camera already configured in $CONFIG_FILE"
  fi
fi

# ── Enable NetworkManager ─────────────────────────────────────────────────────
# ── Store configuration ───────────────────────────────────────────────────────
echo "[6/7] Configuring NetworkManager…"
# Write config file with the generated/provided credentials
install -d "${INSTALL_ROOT}/etc"
(umask 077; cat > "$CONF_FILE") << CONF
ASTROCAM_SSID=${ASTROCAM_SSID:-HQAstroCam}
ASTROCAM_HOTSPOT_PW=${ASTROCAM_HOTSPOT_PW}
ASTROCAM_WIFI_IF=${ASTROCAM_WIFI_IF:-wlan0}
CONF

# Secure the config file and grant access to the astrocam user
chown "$ASTROCAM_USER":"$ASTROCAM_USER" "$CONF_FILE"
chmod 600 "$CONF_FILE"

systemctl enable NetworkManager 2>/dev/null || true
systemctl start  NetworkManager 2>/dev/null || true

# ── Hotspot when no network is known ─────────────────────────────────────────
# One script, started at two moments: once after boot (a Pi that finds no network never
# sees a "down" event) and whenever a connection is lost.
install -d "$(dirname "$HOTSPOT_SCRIPT")"
cat > "$HOTSPOT_SCRIPT" << 'HOTSPOT'
#!/bin/bash
# Turn on the HQAstroCam hotspot unless a network connection comes up in time.
# Usage: astrocam-hotspot <seconds to wait>
setting() { sed -n "s/^$1=//p" /etc/astrocam.conf 2>/dev/null | head -n 1; }
SSID="$(setting ASTROCAM_SSID)"
PW="$(setting ASTROCAM_HOTSPOT_PW)"
WIFI="$(setting ASTROCAM_WIFI_IF)"
[[ -n "$PW" ]] || exit 0

for ((i = 0; i <= ${1:-10}; i += 5)); do
  # "connected (externally)", such as loopback, does not count.
  if nmcli -t -f STATE dev | grep -qx 'connected'; then
    exit 0
  fi
  sleep 5
done
exec nmcli dev wifi hotspot ifname "${WIFI:-wlan0}" con-name Hotspot \
  ssid "${SSID:-HQAstroCam}" password "$PW"
HOTSPOT
chmod 755 "$HOTSPOT_SCRIPT"

cat > "${INSTALL_ROOT}/etc/NetworkManager/dispatcher.d/90-astrocam-hotspot" << 'DISPATCHER'
#!/bin/bash
# A connection was lost: fall back to the hotspot, without blocking NetworkManager.
[[ "$2" == "down" ]] || exit 0
exec systemctl --no-block start astrocam-hotspot.service
DISPATCHER
chmod 755 "${INSTALL_ROOT}/etc/NetworkManager/dispatcher.d/90-astrocam-hotspot"

cat > "${INSTALL_ROOT}/etc/systemd/system/astrocam-hotspot.service" << 'UNIT'
[Unit]
Description=HQAstroCam hotspot when no network is available
After=NetworkManager.service
Wants=NetworkManager.service

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/astrocam-hotspot 30

[Install]
WantedBy=multi-user.target
UNIT

# ── Systemd service ───────────────────────────────────────────────────────────
echo "[7/7] Installing and enabling systemd service…"
cp "$SCRIPT_DIR/astrocam.service" "$SERVICE_FILE"
systemctl daemon-reload
systemctl enable astrocam.service astrocam-hotspot.service
# Do not wait for it: the camera is often only usable after the reboot.
systemctl restart --no-block astrocam.service

echo ""
echo "============================================"
echo " HQAstroCam installed successfully! 🔭"
echo "============================================"
echo ""
echo " Service status : systemctl status astrocam"
echo " Logs           : journalctl -u astrocam -f"
echo " Web UI         : http://<raspberry-pi-ip>:${PORT}"
echo ""
echo " Hotspot credentials (saved in /etc/astrocam.conf):"
echo "   SSID     : ${ASTROCAM_SSID:-HQAstroCam}"
echo "   Password : ${ASTROCAM_HOTSPOT_PW}"
echo "   URL      : http://10.42.0.1:${PORT}"
echo ""
echo " NOTE: A reboot is recommended to fully activate the camera."
echo "       sudo reboot"
echo ""
