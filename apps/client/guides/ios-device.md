# Run Discoveri on an iPhone

Use USB for initial pairing. After pairing, you can deploy and hot-reload over Wi-Fi.

## Set up once

1. On the Mac, install Xcode and the [project tools and pinned Flutter SDK](../README.md). From the repository root, run `task client:setup` and `task client:doctor`.
2. Connect the unlocked iPhone by USB and tap **Trust This Computer**. Select the iPhone in Xcode’s **Window → Devices and Simulators** (Device Hub in newer Xcode) and wait until it is ready. On the phone, enable **Settings → Privacy & Security → Developer Mode**, restart and confirm. [Flutter iOS setup](https://docs.flutter.dev/platform-integration/ios/setup)
3. Open `apps/client/ios/Runner.xcworkspace` in Xcode. Under **Runner target → Signing & Capabilities**, enable **Automatically manage signing** and select your team. Add your Apple Account in Xcode Settings if needed. If Xcode reports a bundle ID conflict, choose a unique bundle ID for Runner.
4. For wireless debugging, unplug the cable and confirm the unlocked phone still appears in the device list below. If it disappears, reconnect USB and check its pairing in Xcode. [Apple wireless device setup](https://developer.apple.com/documentation/xcode/managing-your-simulated-and-physical-devices-in-device-hub)

## Run and check search

From the repository root, find the iPhone device ID.

```sh
task client:mobile:list PLATFORM=ios
```

Copy the ID under **Connected physical devices**. Replace `YOUR_IPHONE_ID` below.

```sh
task dev:warm-start PLATFORM=ios DEVICE='YOUR_IPHONE_ID'
```

Search for **Kid A** and look for Radiohead’s album. Press `r` to hot reload or `q` to quit.
