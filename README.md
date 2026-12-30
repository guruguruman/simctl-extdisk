# simctl-extdisk

Store iOS Simulator devices and Android Virtual Devices (AVDs) on a writable external APFS volume on macOS. Requires /usr/bin/python3 (Python 3.9+). For iOS, the CLI passes arguments to Xcode's `xcrun simctl --set <directory>` and preserves JSON output and exit status.

## Install and configure iOS

Install Xcode and the required iOS runtimes. Verify that `xcrun simctl help` works. Clone or copy this project and run the following commands from its root. Replace MyDisk with the mounted volume name.

```zsh
./simctl-extdisk setup "/Volumes/MyDisk"
export PATH="$HOME/.local/bin:$PATH"
simctl-extdisk doctor
simctl-extdisk list runtimes
simctl-extdisk list devicetypes
```

Add the export line to your shell startup file if needed. The default directory is `dev/runtime/ios-simulators` on the selected volume. For a second Mac, choose a separate directory during setup with `--relative dev/runtime/ios-simulators-macbook`. Never open one device set on two Macs at once.

## Run an app

Use `simctl-extdisk list devices -j` to find a device and reuse its UDID. To create a test device, choose an installed device type. This example uses the latest compatible runtime.

```zsh
udid=$(simctl-extdisk create "QA iPhone" "iPhone 17") || exit 1
simctl-extdisk bootstatus "$udid" -b
simctl-extdisk launch "$udid" com.apple.Preferences
simctl-extdisk shutdown "$udid"
```

To test your own app, run these commands while the device is booted.

```zsh
simctl-extdisk install "$udid" "/path/to/My App.app"
simctl-extdisk launch "$udid" com.example.myapp
```

## Android Emulator

Install Android Emulator, Android SDK Command-line Tools (latest), a compatible Java runtime and a system image through Android Studio or your SDK manager. Set `ANDROID_HOME` if the SDK is outside `~/Library/Android/sdk`. The CLI uses `emulator/emulator` and `cmdline-tools/latest/bin/avdmanager` in the same SDK.

For Android alone, run `./simctl-extdisk` from this repository or add the repository to PATH. Android setup registers the directory independently of the iOS installer. Replace the package ID below with one installed on your Mac.

```zsh
simctl-extdisk android setup /Volumes/MyDisk
simctl-extdisk android doctor
simctl-extdisk android create QA 'system-images;android-35;google_apis;arm64-v8a'
simctl-extdisk android list
simctl-extdisk android boot QA
```

- Use `--relative dev/runtime/avds-laptop` during setup for a per-Mac directory. Use `--adopt` only after reviewing an existing directory. Keep iOS and Android in separate folders.
- The [AVD home](https://developer.android.com/tools/variables) is set only for child processes. Android Studio, SDK packages, system images and existing devices are left in place. Registration is stored in `~/.config/simctl-extdisk/android.json`.
- Use trusted AVDs only. The CLI checks each descriptor's absolute path and skips missing or out-of-directory devices. A disk rename can invalidate absolute paths. Inspect any skipped descriptors before reuse.
- Add `--headless` to boot without a window or audio. Use `adb devices` and `adb -s SERIAL emu avd name` to identify the correct emulator before running `adb -s SERIAL emu kill`. Wait for shutdown before disconnecting the drive.

## iOS scope and safety

- Xcode Run and plain `xcrun simctl` use the default device set. Setup leaves existing devices and runtimes in place. Use this CLI explicitly in automation.
- For `delete` and `erase`, specify one UDID from the external set. The CLI checks the device path and rejects bulk deletion, directory overrides and shared runtime changes. See `COMMANDS` in the script for supported operations.
- Shut down devices before disconnecting the disk. The CLI stops if it cannot verify the registered directory. Use encrypted APFS for sensitive data.

## Install and update

Setup installs a copy at `~/.local/bin/simctl-extdisk` and records the volume UUID and relative path in `~/.config/simctl-extdisk/config.json`. This lets the CLI find a renamed volume and distinguish disks with identical names. Choose an empty directory or inspect the existing device set before using `--adopt`.

After updating the source, repeat setup with the same location. Use `--replace` for an unmanaged or locally modified executable. Setup saves it as `~/.config/simctl-extdisk/previous-command` and refuses to overwrite that backup. To switch directories, shut down devices, move config.json to a safe location and run setup again.

## Verify

Run `/usr/bin/python3 -IB -m unittest discover -v` for tests using mocks and temporary directories. For a live check, verify the path with `doctor`, inspect `list devices -j`, then boot and shut down only a new test device. Compare the default and external device lists before and after.
