# Installation and maintenance

## Debian package (recommended)

```sh
sudo apt-get install --no-install-recommends python3-dbus-fast python3-nacl bluez iw usbutils
sudo dpkg -i root-rid_1.0.2_all.deb
root-rid --version
```

Dependencies are not installed by package maintainer scripts. BLE needs
python3-dbus-fast for BlueZ power/discovery ownership. PyNaCl is optional for
CPBS session tests. Core offline functions use only the standard library.
The original Python Bleak backend is optional and requires a separately
installed python3-bleak plus compatible BlueZ passive monitor API.

Package installs only `/usr/lib/root-rid`, `/usr/bin/root-rid`, a desktop entry,
and `/usr/share/APPLaunch/applications/root-rid.desktop`. No kernel, module,
sudoers, network configuration or existing launcher entries are changed. The
M5 launcher entry uses its existing terminal renderer and existing CLI icon.
On a generic Linux system without M5 APPLaunch, the extra entry is harmless.

Update by installing a newer .deb with `sudo dpkg -i`. SQLite history/settings
remain outside the package. `postinst` compiles checked-hash Python bytecode to
avoid stale code after updates with reproducible file timestamps.

Remove with `sudo dpkg -r root-rid`. This removes packaged files and leaves user
history, settings, dependencies and SSH credentials in place. Dependencies are
shared system packages and are not removed automatically. Remove user history
only through the explicit history-delete action or after backing it up.

## Source installation

```sh
sudo ./install.sh --launcher
./install.sh --destdir /tmp/root-rid-stage --launcher
./uninstall.sh --destdir /tmp/root-rid-stage
sudo ./uninstall.sh
```

The manifest installer refuses an unrelated existing install directory or
unrelated `root-rid` command. It deletes only owned files on uninstall. Source
uninstall should not be used for a dpkg-managed install; use dpkg there.

## Build and verification

```sh
python3 -m unittest discover -s tests -v
python3 scripts/tui_smoke.py
python3 scripts/soak.py 60
python3 scripts/build_deb.py
```

The .deb builder uses standard Python ar/tar/gzip generation and can run on a
Mac. Native validation uses `dpkg-deb` on the Cardputer. Build output is in dist/.
To cross-check the C reference, clone the pinned OpenDroneID repository into
upstream/opendroneid-core-c, then compile scripts/reference_check.c with
libopendroneid/opendroneid.c and run scripts/crosscheck.py with the binary path.

## USB / SSH access

CardputerZero supports ADB using the right-side USB-C port and USB-SW left.
Enable ADB in the device launcher settings, then use:

```sh
adb devices
adb forward tcp:22247 tcp:22
ssh -p 22247 your-user@127.0.0.1
```

Configure your own SSH key and verify the host fingerprint. Never commit private
keys, authorized_keys, local connection settings or raw host diagnostic dumps.
In USB Host mode (USB-SW right), the internal hub and USB-A dongle are available,
but the ADB link disconnects. Use the local launcher or reachable network SSH.

Official guide: https://docs.m5stack.com/en/compute/cardputerzero/adb
