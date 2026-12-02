import pytest

from dextop_core import (
    AUDIO_COMPUTER,
    AUDIO_PHONE,
    DEFAULT_CONFIG,
    DISPLAY_DEX,
    DISPLAY_MIRROR,
    QUALITY_AUTO,
    STREAM_QUALITY_PRESETS,
    STREAM_WIFI_ARGS,
    build_scrcpy_command,
    is_wifi_device,
    migrate_config,
    parse_adb_devices,
    parse_mdns_pairing,
    parse_wpctl_sinks,
    split_host_port,
)

USB = "R58N12ABCDE"
WIFI_IP = "192.168.1.42:37011"
WIFI_MDNS = "adb-R58N12ABCDE-AbCdEf._adb-tls-connect._tcp"


@pytest.mark.parametrize(
    "device_id, expected",
    [
        (USB, False),
        ("emulator-5554", False),
        (WIFI_IP, True),
        ("[fe80::1]:5555", True),
        (WIFI_MDNS, True),
    ],
)
def test_is_wifi_device(device_id, expected):
    assert is_wifi_device(device_id) is expected


@pytest.mark.parametrize(
    "address, expected",
    [
        (WIFI_IP, ("192.168.1.42", "37011")),
        ("fe80::1:5555", ("fe80::1", "5555")),
        (USB, None),
        (WIFI_MDNS, None),
    ],
)
def test_split_host_port(address, expected):
    assert split_host_port(address) == expected


ADB_DEVICES = f"""List of devices attached
{USB}\tdevice
{WIFI_IP}\tdevice
{WIFI_MDNS}\tdevice
emulator-5554\toffline
R58XYZ\tunauthorized

"""


@pytest.mark.parametrize(
    "output, expected",
    [
        (ADB_DEVICES, [USB, WIFI_IP, WIFI_MDNS]),
        ("List of devices attached\n\n", []),
        ("", []),
        # The header line is never a device, even if it looked like one
        ("R58N12ABCDE\tdevice\n", []),
    ],
)
def test_parse_adb_devices(output, expected):
    assert parse_adb_devices(output) == expected


MDNS_HEADER = "List of discovered mdns services\n"


@pytest.mark.parametrize(
    "output, expected",
    [
        (
            MDNS_HEADER
            + "adb-R58N12ABCDE-AbCdEf\t_adb-tls-connect._tcp\t192.168.1.42:37011\n"
            + "studio-AbC123\t_adb-tls-pairing._tcp\t192.168.1.42:41235\n",
            ("192.168.1.42", "41235"),
        ),
        (MDNS_HEADER + "studio-AbC123\t_adb-tls-pairing._tcp\tfe80::1:41235\n", ("fe80::1", "41235")),
        # Not waiting for pairing yet
        (MDNS_HEADER + "adb-R58N12ABCDE-AbCdEf\t_adb-tls-connect._tcp\t192.168.1.42:37011\n", None),
        # Malformed address on the first line: take the next valid one
        (
            MDNS_HEADER
            + "studio-A\t_adb-tls-pairing._tcp\t192.168.1.42\n"
            + "studio-B\t_adb-tls-pairing._tcp\t192.168.1.42:port\n"
            + "studio-C\t_adb-tls-pairing._tcp\t192.168.1.50:40000\n",
            ("192.168.1.50", "40000"),
        ),
        (MDNS_HEADER, None),
    ],
)
def test_parse_mdns_pairing(output, expected):
    assert parse_mdns_pairing(output) == expected


WPCTL_STATUS = """PipeWire 'pipewire-0' [1.0.5, user@host, cookie:123]
 └─ Clients:
        33. xdg-desktop-portal                  [1.0.5, user@host, pid:1234]

Audio
 ├─ Devices:
 │      42. Built-in Audio                      [alsa]
 │
 ├─ Sinks:
 │  *   50. Built-in Audio Analog Stereo        [vol: 0.40]
 │      63. HDMI / DisplayPort 1 Output         [vol: 1.00]
 │      70. Bluetooth Headset
 │
 ├─ Sink endpoints:
 │
 ├─ Sources:
 │  *   51. Built-in Audio Analog Stereo        [vol: 1.00]
"""


def test_parse_wpctl_sinks_reads_only_the_sinks_section():
    assert parse_wpctl_sinks(WPCTL_STATUS) == {
        "Built-in Audio Analog Stereo": "50",
        "HDMI / DisplayPort 1 Output": "63",
        "Bluetooth Headset": "70",
    }


@pytest.mark.parametrize("output", ["", "Audio\n ├─ Sinks:\n │\n ├─ Sources:\n"])
def test_parse_wpctl_sinks_without_sinks(output):
    assert parse_wpctl_sinks(output) == {}


@pytest.mark.parametrize(
    "saved, expected",
    [
        ("Default", AUDIO_COMPUTER),
        ("Default (system)", AUDIO_COMPUTER),
        ("Phone Only (No Audio Forwarding)", AUDIO_PHONE),
        (AUDIO_PHONE, AUDIO_PHONE),
        ("HDMI / DisplayPort 1 Output", "HDMI / DisplayPort 1 Output"),
        ("", ""),
    ],
)
def test_migrate_config_renames_old_audio_labels(saved, expected):
    config = migrate_config({"selected_sink": saved, "display_dpi": "200"})
    assert config == {"selected_sink": expected, "display_dpi": "200"}


def test_migrate_config_without_audio_choice():
    assert migrate_config({})["selected_sink"] == ""


def test_default_config_uses_dex_display():
    assert DEFAULT_CONFIG["display_mode"] == DISPLAY_DEX


def scrcpy(device=USB, audio=AUDIO_COMPUTER, display=DISPLAY_DEX, dpi="160",
           quality=QUALITY_AUTO, config=None, use_inhibit=False):
    return build_scrcpy_command(device, audio, display, dpi, quality, config or {}, use_inhibit)


def test_scrcpy_command_default_usb_session():
    assert scrcpy() == [
        "scrcpy", "-s", USB,
        "--turn-screen-off", "--stay-awake", "--disable-screensaver",
        "--audio-codec=aac",
        "--new-display=1920x1080/160",
    ]


def test_scrcpy_command_wrapped_in_systemd_inhibit():
    cmd = scrcpy(use_inhibit=True)
    assert cmd[:4] == ["systemd-inhibit", "--what=idle", "--who=DeXtop Mode", "--why=Using desktop mode"]
    assert cmd[4:] == scrcpy()


@pytest.mark.parametrize(
    "audio, expected, absent",
    [
        (AUDIO_COMPUTER, "--audio-codec=aac", "--no-audio"),
        ("Built-in Audio Analog Stereo", "--audio-codec=aac", "--no-audio"),
        (AUDIO_PHONE, "--no-audio", "--audio-codec=aac"),
    ],
)
def test_scrcpy_command_audio(audio, expected, absent):
    cmd = scrcpy(audio=audio)
    assert expected in cmd
    assert absent not in cmd


@pytest.mark.parametrize(
    "display, dpi, expected",
    [
        (DISPLAY_DEX, "160", ["--new-display=1920x1080/160"]),
        (DISPLAY_DEX, "240", ["--new-display=1920x1080/240"]),
        (DISPLAY_MIRROR, "240", []),
    ],
)
def test_scrcpy_command_display(display, dpi, expected):
    cmd = scrcpy(display=display, dpi=dpi)
    assert [arg for arg in cmd if arg.startswith("--new-display")] == expected


@pytest.mark.parametrize(
    "device, quality, expected",
    [
        (USB, QUALITY_AUTO, []),
        (WIFI_IP, QUALITY_AUTO, STREAM_WIFI_ARGS),
        (WIFI_MDNS, QUALITY_AUTO, STREAM_WIFI_ARGS),
        (USB, "Smooth (low latency)", ["--video-bit-rate=2M", "--max-fps=30"]),
        (WIFI_IP, "High quality", ["--video-bit-rate=16M"]),
        (USB, "Balanced", STREAM_WIFI_ARGS),
        # Unknown value (hand-edited config, removed preset): falls back to Auto
        (WIFI_IP, "Ultra", STREAM_WIFI_ARGS),
        (USB, "Ultra", []),
    ],
)
def test_scrcpy_command_stream_quality(device, quality, expected):
    cmd = scrcpy(device=device, quality=quality)
    assert [arg for arg in cmd if arg.startswith(("--video-bit-rate", "--max-fps"))] == expected


def test_every_quality_preset_is_handled():
    for quality in STREAM_QUALITY_PRESETS:
        assert scrcpy(quality=quality)[0] == "scrcpy"


@pytest.mark.parametrize(
    "config, expected",
    [
        ({}, []),
        ({"mouse_uhid": True}, ["--mouse=uhid"]),
        ({"keyboard_uhid": True}, ["--keyboard=uhid"]),
        ({"clipboard_sync": False}, ["--no-clipboard-autosync"]),
        (
            {"mouse_uhid": True, "keyboard_uhid": True, "clipboard_sync": False},
            ["--mouse=uhid", "--keyboard=uhid", "--no-clipboard-autosync"],
        ),
    ],
)
def test_scrcpy_command_input_options(config, expected):
    assert scrcpy(config=config)[len(scrcpy()):] == expected


def test_scrcpy_command_does_not_share_preset_lists():
    first = scrcpy(device=WIFI_IP, config={"mouse_uhid": True})
    second = scrcpy(device=WIFI_IP)
    assert "--mouse=uhid" in first
    assert "--mouse=uhid" not in second
    assert STREAM_WIFI_ARGS == ["--video-bit-rate=4M", "--max-fps=60"]
