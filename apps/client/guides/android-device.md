# Run Discoveri on an Android phone

You can run and hot-reload Discoveri over USB or Wi-Fi. The app uses bundled search results.

## Set up once

1. Install the [project tools and pinned Flutter SDK](../README.md), Android Studio and its Android SDK Platform-Tools. From the repository root, run `task client:setup` and `task client:doctor`. Resolve any Android toolchain errors.
2. On the phone, open **Settings → About phone** and tap **Build number** seven times to unlock **Developer options**. On some phones, Build number is under **Software information**.
3. Choose a connection.
   - **USB:** Enable **USB debugging** in Developer options, connect a data-capable cable, unlock the phone and approve the computer’s debugging fingerprint.
   - **Wi-Fi (Android 11+):** Connect both devices to the same Wi-Fi. Enable **Wireless debugging** in Developer options. In Android Studio’s device menu choose **Pair Devices Using Wi-Fi**. On the phone select **Pair device with QR code** and scan the QR code from Android Studio. Unplug USB to verify wireless discovery. [Android device pairing](https://developer.android.com/studio/run/device)

## Run and check search

From the repository root, find the Android device ID.

```sh
task client:mobile:list PLATFORM=android
```

Copy the ID under **Connected physical devices**. Replace `YOUR_ANDROID_ID` below.

```sh
task dev:warm-start PLATFORM=android DEVICE='YOUR_ANDROID_ID'
```

Search for **Kid A** and look for Radiohead’s album. Press `r` to hot reload or `q` to quit.

**Phone missing or disconnected?** Unlock it and check USB authorization or Wireless debugging. Rerun the device list after switching between USB and Wi-Fi, since the device ID can change.
