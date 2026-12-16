# Filament Tracker Personal — modified by Amessiah

This fork adds private GitHub synchronization and an Android client, hides the AMS and Help menus, and adds Windows tray startup and automatic updates. It is based on [xserggio/FilamentTracker](https://github.com/xserggio/FilamentTracker); see the original repository for the program's features and full manual.

## Changes in this fork

- **Android:** Dashboard, Inventory, History and Statistics; add or open spools, change spare counts and remaining weight, and create, edit or delete print records. AMS is not included.
- **Private GitHub sync:** Windows and Android exchange inventory and print history through `tracker/snapshot.json` on a separate branch of a private repository. The Windows app uploads local edits within seconds while running and checks remote changes hourly; Android saves edits immediately and can work when the PC is off. A conflict stops the overwrite so you can choose the copy to keep. Local preferences, Bambu Studio cache and AMS records stay on the PC.
- **Windows:** The X hides the window in the tray; the tray menu has Open and Exit. Optional Start with Windows launches hidden. Installed builds check this fork's GitHub Releases for updates and keep the `data/` folder.
- **Interface:** AMS and Help navigation items are hidden. Existing local AMS records are not deleted.
- **Privacy:** The private repository address, branch and sync state are stored locally in `data/`; the Windows token is stored in Windows Credential Manager and the Android token is encrypted with Android Keystore. Neither is embedded in this public repository or the builds.

## Download

- **Windows:** [Filament-Tracker-Personal.exe](https://github.com/cookins/FilamentTracker-Personal/releases/download/v0.1.0/Filament-Tracker-Personal.exe)
- **Android:** [Filament-Tracker-Personal-Android.apk](https://github.com/cookins/FilamentTracker-Personal/releases/download/v0.1.0/Filament-Tracker-Personal-Android.apk)

The Android APK is a debug build for direct installation, not a Play Store release. On Windows, keep the executable in a writable folder; its `data/` folder appears alongside it. To migrate from the original program, close both apps and copy the original `data/` folder next to this fork's executable, keeping a backup.

## Set up synchronization

1. In the Windows app's **Settings → Private GitHub sync**, enter your private `owner/repository`, the `filament-tracker-data` branch and a fine-grained GitHub token restricted to that repository with **Contents: Read and write**. Make the first upload from Windows.
2. In Android, enter the same repository and branch with a separately created token restricted to that repository. The phone then loads the Windows snapshot.

The branch is separate from your existing repository's `main`. If both devices changed data since their last sync, resolve the conflict in Windows Settings or refresh Android before retrying its edit. GitHub keeps earlier snapshots in its commit history. Do not paste tokens into the repository.

## Source and license

Original application and manual: [xserggio/FilamentTracker](https://github.com/xserggio/FilamentTracker). This fork retains its [MIT license](LICENSE).
