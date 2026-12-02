"""DeXtop Mode logic that does not need a GUI: parsing of adb / wpctl output,
config migration and scrcpy command line. Kept free of tkinter so it can be tested."""
import re

# Display modes
DISPLAY_DEX = "Secondary Display (DeX)"
DISPLAY_MIRROR = "Main Display Mirroring"

# Audio choices: phone sound forwarded to the computer (default), or kept on the phone
AUDIO_COMPUTER = "Computer speakers (default)"
AUDIO_PHONE = "Phone speaker (no forwarding)"
# Labels saved by versions up to 1.1.4
LEGACY_AUDIO_LABELS = {
    "Default": AUDIO_COMPUTER,
    "Default (system)": AUDIO_COMPUTER,
    "Phone Only (No Audio Forwarding)": AUDIO_PHONE,
}

# Stream quality presets (extra scrcpy arguments). None = "Auto": picked from the connection type.
QUALITY_AUTO = "Auto (USB / Wi-Fi)"
STREAM_USB_ARGS = []  # scrcpy defaults (8 Mbps, uncapped fps): fine over a cable
STREAM_WIFI_ARGS = ["--video-bit-rate=4M", "--max-fps=60"]
STREAM_QUALITY_PRESETS = {
    QUALITY_AUTO: None,
    "Smooth (low latency)": ["--video-bit-rate=2M", "--max-fps=30"],
    "Balanced": STREAM_WIFI_ARGS,
    "High quality": ["--video-bit-rate=16M"],
}

DEFAULT_CONFIG = {
    "last_ip": "",
    "last_port": "",
    "timeout_handling": True,
    "selected_sink": "",
    "mouse_uhid": False,
    "keyboard_uhid": False,
    "clipboard_sync": True,
    "fix_oneui_gestures": True,
    "display_mode": DISPLAY_DEX,
    "display_dpi": "160",
}


def is_wifi_device(device_id):
    """ADB over Wi-Fi: 'ip:port' or an mDNS name ('adb-XXXX._adb-tls-connect._tcp')."""
    return ":" in device_id or "._adb-tls-connect" in device_id


def split_host_port(address):
    """'ip:port' -> ('ip', 'port'). Splits on the last ':' so IPv6 addresses stay whole.
    Returns None when there is no port."""
    if ":" not in address:
        return None
    host, port = address.rsplit(":", 1)
    return host, port


def parse_adb_devices(output):
    """Serials of the devices ready to use in the output of `adb devices`."""
    devices = []
    for line in output.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device":
            devices.append(parts[0])
    return devices


def parse_mdns_pairing(output):
    """(ip, port) of the first phone waiting for QR pairing in `adb mdns services`, or None."""
    for line in output.splitlines():
        if "_adb-tls-pairing" not in line:
            continue
        parts = line.split()
        # ip:port is always the last token
        address = split_host_port(parts[-1]) if parts else None
        if address and address[1].isdigit():
            return address
    return None


def parse_wpctl_sinks(output):
    """{sink name: sink id} from the 'Sinks:' section of `wpctl status`."""
    sinks = {}
    in_sinks = False
    for line in output.splitlines():
        if "Sinks:" in line:
            in_sinks = True
            continue
        if in_sinks:
            # End of the sinks section
            if "├─" in line or "└─" in line or line.strip() == "" or "Sources:" in line:
                if not ("Sinks:" in line or "│" in line):
                    in_sinks = False
                    continue
            match = re.search(r"(\d+)\.\s+(.*?)(?:\s+\[vol:|\s*$)", line)
            if match:
                sinks[match.group(2).strip()] = match.group(1)
    return sinks


def migrate_config(config):
    """Upgrade a config saved by an older version (audio labels renamed in 1.1.5)."""
    sink = config.get("selected_sink", "")
    config["selected_sink"] = LEGACY_AUDIO_LABELS.get(sink, sink)
    return config


def build_scrcpy_command(device, selected_audio, display_mode, dpi, quality, config, use_inhibit):
    """Full command line launching the DeX session.

    use_inhibit: wrap scrcpy in systemd-inhibit to keep the computer awake (Linux)."""
    scrcpy_cmd = [
        "scrcpy",
        "-s", device,
        "--turn-screen-off",
        "--stay-awake",
        "--disable-screensaver",
    ]

    if selected_audio == AUDIO_PHONE:
        scrcpy_cmd.append("--no-audio")
    else:
        scrcpy_cmd.append("--audio-codec=aac")

    if use_inhibit:
        cmd = ["systemd-inhibit", "--what=idle", "--who=DeXtop Mode", "--why=Using desktop mode"] + scrcpy_cmd
    else:
        cmd = scrcpy_cmd

    if display_mode == DISPLAY_DEX:
        cmd.append(f"--new-display=1920x1080/{dpi}")

    # Stream quality: Wi-Fi cannot sustain scrcpy's default 8 Mbps without
    # queuing frames (= lag), so "Auto" lowers the bitrate for Wi-Fi devices
    preset = STREAM_QUALITY_PRESETS.get(quality, STREAM_QUALITY_PRESETS[QUALITY_AUTO])
    if preset is None:
        preset = STREAM_WIFI_ARGS if is_wifi_device(device) else STREAM_USB_ARGS
    cmd.extend(preset)

    if config.get("mouse_uhid", False):
        cmd.append("--mouse=uhid")
    if config.get("keyboard_uhid", False):
        cmd.append("--keyboard=uhid")
    # Clipboard sync is enabled by default
    if not config.get("clipboard_sync", True):
        cmd.append("--no-clipboard-autosync")
    return cmd
