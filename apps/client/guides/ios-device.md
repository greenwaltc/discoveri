# Run Discoveri on an iPhone

Use USB for initial pairing. After pairing, you can deploy and hot-reload over Wi-Fi. Keep the Mac and iPhone on the same Wi-Fi for local search, even when Flutter is connected by cable.

## Set up once

1. On the Mac, install Xcode and the [project tools and pinned Flutter SDK](../README.md). Install Caddy with `brew install caddy`. From the repository root, run `task client:setup` and `task client:doctor`.
2. Connect the unlocked iPhone by USB and tap **Trust This Computer**. Select the iPhone in Xcode’s **Window → Devices and Simulators** (Device Hub in newer Xcode) and wait until it is ready. On the phone, enable **Settings → Privacy & Security → Developer Mode**, restart and confirm. [Flutter iOS setup](https://docs.flutter.dev/platform-integration/ios/setup)
3. Open `apps/client/ios/Runner.xcworkspace` in Xcode. Under **Runner target → Signing & Capabilities**, enable **Automatically manage signing** and select your team. Add your Apple Account in Xcode Settings if needed. If Xcode reports a bundle ID conflict, choose a unique bundle ID for Runner.
4. For wireless debugging, unplug the cable and confirm the unlocked phone still appears in the device list below. If it disappears, reconnect USB and check its pairing in Xcode. [Apple wireless device setup](https://developer.apple.com/documentation/xcode/managing-your-simulated-and-physical-devices-in-device-hub)

## Run and check search

To search the isolated relational catalog, add `LOCAL_CATALOG=relational` to the warm-start command below. The task starts that Supabase destination, applies pending migrations and sends the phone through Caddy to its API on port 55321. Import or recover a relational generation before testing known hits. The default uses the regular development project. [Relational import guide](../../../services/catalog-relational-worker/README.md)


From the repository root, find the iPhone device ID.

```sh
task client:mobile:list PLATFORM=ios
```

Copy the ID under **Connected physical devices**. Replace `YOUR_IPHONE_ID` below. Leave both Supabase settings unset so the task discovers the local project and starts Caddy.

```sh
task dev:warm-start PLATFORM=ios DEVICE='YOUR_IPHONE_ID'
```

1. **Check HTTPS trust.** While the task runs, open the printed Safari URL on the iPhone. If Safari reports a certificate warning, AirDrop the generated `.local/Discoveri-Caddy.mobileconfig` from this Mac. Install it under **Settings → General → VPN & Device Management**, then enable **Caddy Local Authority** in **Settings → General → About → Certificate Trust Settings**. Reload the URL. This is normally a one-time step per phone and Mac. Apple Configurator can also install the profile over USB with **Actions → Add → Profiles**. [Apple certificate trust](https://support.apple.com/en-us/102390) · [Apple Configurator](https://support.apple.com/guide/apple-configurator-mac/add-or-remove-configuration-profiles-cadb67fcd4f/mac)
2. **Check the app.** Allow **Local Network** access when Discoveri prompts. Search for **Kid A** and look for Radiohead results in the seeded catalog. Press `r` in the terminal to hot reload or `q` to quit. Caddy stops with Flutter. [Local Docker setup](../../../project_plan/local-development.md#install-host-tools-for-the-work-you-do)

**Safari cannot connect?** Check that the task is still running, the Mac firewall permits Caddy on TCP 8443, and the Wi-Fi allows devices to reach one another. If the task reports that port 8443 is occupied, quit the previous proxy session. To use a hosted database, see [hosted Supabase settings](../README.md#use-a-hosted-supabase-project-on-a-phone).
