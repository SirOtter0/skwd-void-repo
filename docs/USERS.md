# Use Skwd-wall on Void Linux

This external community port targets Void Linux x86_64 glibc with runit. Start with the [installation guide](INSTALLATION.md).

Start Skwd-wall as your desktop user. If Deck is already running in the session, reuse it. [Startup commands](../README.md#running-skwd-wall)

## Installation and updates

The [recommended native installation](INSTALLATION.md#install-with-native-xbps) uses the public repository. The [authenticated channel](VERIFIED-INSTALL.md#authenticated-installation) adds signed index and freshness checks. The [advanced manual procedure](VERIFIED-INSTALL.md#advanced-manual-verification) verifies a versioned release directly.

**Do you still have beta29?** [Follow these steps instead](#update-from-beta29-to-101) for the update to 1.0.1.

Close Skwd before each update, and start it again afterwards: programs of two versions do not work together. Native users update with `sudo xbps-install -Su`. XBPS resolves the exact Wall dependencies for Deck and Paper and updates Lens if it is installed. For authenticated users, run:

```sh
sudo /usr/local/sbin/skwd-xbps-sync && sudo xbps-install -Su
```

Run one daemon for each set of data directories. Two daemons on the same data overwrite each other's history.

Keep a backup of Skwd settings and catalogue data, and retain a previous verified package set for rollback. If the authenticated origin is unavailable or verification fails, its helper keeps the previous snapshot. Plain XBPS uses that snapshot and continues to use the configured Void repositories for the rest of the system.

## Update from beta29 to 1.0.1

Programs of the two versions do not work together, and version 1.0.1 moves the wallpaper history, the state of each monitor and some settings. So close everything and make a backup before you update.

**1. Get the data helper.** It needs Python (`sudo xbps-install -S python3`). [Read it first](../scripts/skwd-data.py) if you like.

```bash
curl -q --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
    'https://raw.githubusercontent.com/SirOtter0/skwd-void-repo/main/scripts/skwd-data.py' --output ~/skwd-data.py &&
printf '%s  %s\n' '0126576bfd94350294d5c11f641d2787158dfaca7eb93dfaac9ce8525589f2e7' ~/skwd-data.py | sha256sum --strict -c -
```

**2. Turn off whatever restarts Skwd**, if you set that up, but leave Skwd running. For a runit service of yours, use `sv once` with its directory. In a script with a loop, remove the loop. A line that only starts Skwd at login can stay.

**3. Close Skwd and save your data.** Run this as your desktop user while Skwd is running, so that it can see which directories Skwd uses:

```sh
python3 ~/skwd-data.py backup
```

It closes Wall, the daemon, Paper and its renderers. Then it writes a new archive in your home and checks it. **Note the file name in its last line**: this is the copy that takes you back to beta29. The lines above it list what it holds. Your wallpaper folders, the Lens and drawing models, and most files that you linked from elsewhere are not included.

**If you chose other directories for Skwd**, such as your own cache folder, the helper names them and saves nothing until you confirm that only Skwd uses them. This matters because a restore replaces each directory as a whole. Check what they hold, and repeat the command as it tells you, for example:

```sh
python3 ~/skwd-data.py backup --mine ~/MY-CACHE
```

It always refuses the directories that it knows other programs use, such as `~/.config` or your pictures, and the ones that hold your wallpaper folders. It cannot know every other use. In that case give Skwd a directory of its own, or copy its files by hand.

If Skwd is not running, the helper lists the directories that your terminal would give it and saves nothing. Start Skwd and repeat the command. If Skwd cannot start and the list is right, add `--this-shell`.

**4. Update before you open Skwd again.** If you use the authenticated channel, [renew its helper first](VERIFIED-INSTALL.md#renew-the-helper). Do not log out in between if your session starts Skwd.

```sh
sudo xbps-install -Su
```

With the authenticated channel, use this instead:

```sh
sudo /usr/local/sbin/skwd-xbps-sync && sudo xbps-install -Su
```

**5. Start Skwd** as usual, and turn on again what you turned off (`sv up` for a runit service). XBPS also installs `DirectXShaderCompiler` from the official Void repository. Paper uses it for Wallpaper Engine scenes.

## Switching repository methods

**Before you switch from beta29, [close Skwd and back up your data](#update-from-beta29-to-101)**, steps 1 to 3. For any other version, close Skwd first. The update at the end of either method replaces the programs. Start Skwd again when it has finished.

Use only one Skwd repository for routine XBPS transactions. Both methods use `/etc/xbps.d/30-skwd-void.conf`. Check for duplicate Skwd declarations in `/etc/xbps.d` and `/usr/share/xbps.d` before switching. Wait for XBPS and synchronization to finish before editing the file.

**Authenticated to native.** This is an explicit choice to use native package signatures without the channel's signed index and freshness checks. Probe the native origin and check its key fingerprint against the independent reference in the [installation guide](INSTALLATION.md#install-with-native-xbps):

```sh
sudo xbps-install -i -R https://sirotter0.github.io/skwd-void-repo -S
sudoedit /etc/xbps.d/30-skwd-void.conf
```

Replace the repository line only if it currently says `repository=/var/lib/skwd-xbps/current`. Set it to `repository=https://sirotter0.github.io/skwd-void-repo`. Keep the helper and its snapshots if you might switch back. Then run `sudo xbps-install -Su`.

**Native to authenticated.** Install and verify the helper as documented, then run `sudo /usr/local/sbin/skwd-xbps-sync` without `--configure` to authenticate a local snapshot. Use `sudoedit /etc/xbps.d/30-skwd-void.conf` to replace the native URL with `repository=/var/lib/skwd-xbps/current`. Use the authenticated update command thereafter. Both migrations keep installed packages and user data. Check any manually configured XBPS holds or repository locks if packages do not move to the selected repository.

## Uninstalling

Close Skwd with `python3 ~/skwd-data.py stop` or log out. Review the dry run before removing the packages, and omit `skwd-lens-local` from both commands if it is not installed. Verify package database integrity afterward.

```sh
sudo xbps-remove -n skwd-wall-v2-local skwd-deck-local skwd-lens-local skwd-paper-local
```

```sh
sudo xbps-remove skwd-wall-v2-local skwd-deck-local skwd-lens-local skwd-paper-local
sudo xbps-pkgdb -a
```

Your configuration, catalogue and cache remain in your user directories.

To remove the Skwd repository, remove its configuration after checking which method it selects. Remove the helper only if you installed it for authenticated updates. The verified snapshots under `/var/lib/skwd-xbps` remain available for recovery.

```sh
sudo unlink /etc/xbps.d/30-skwd-void.conf
# If you installed the authenticated helper and no longer need it:
sudo unlink /usr/local/sbin/skwd-xbps-sync
```


## Rollback

Restore the previous coordinated package set from a verified local snapshot. Authenticate its signed manifest and package signatures when available. For the historical beta29_1 backup, match the whole backup against its original trusted manifest. Keep the current snapshot.

**Turn off whatever restarts Skwd, but leave Skwd running.** The helper needs it to find your directories. This command closes Skwd and makes a separate copy of your present data:

```sh
python3 ~/skwd-data.py backup
```

If you do not have the helper, [get it here](#update-from-beta29-to-101). Do not start Skwd again until the packages, and your data if you restore it, are in place.

Run the following in Bash. Enter the absolute directory containing the verified index and the required packages. Snapshots of the authenticated channel are readable only by root: list them with `sudo ls /var/lib/skwd-xbps`. Each is a `snapshot-…` directory. Enter the exact version, such as `1.0.0beta29_3`. The command always selects Wall, Deck and Paper at that version. It selects Lens at the same version only if Lens is currently installed.

```bash
set -euo pipefail
read -r -p 'Verified repository directory: ' previous
read -r -p 'Exact package version: ' previous_version
[[ $previous == /* ]]
sudo test -f "$previous/x86_64-repodata"
[[ $previous_version =~ ^[0-9]+\.[0-9]+\.[0-9]+(beta[0-9]+)?_[1-9][0-9]*$ ]]
components=(skwd-wall-v2-local skwd-deck-local skwd-paper-local)
if xbps-query -p pkgver skwd-lens-local >/dev/null 2>&1; then
    components+=(skwd-lens-local)
fi
old=()
for name in "${components[@]}"; do
    old+=("$name-$previous_version")
done
sudo xbps-install -i -M -n -f -R "$previous" "${old[@]}"
```

Proceed when the dry run selects only the listed packages at the exact version and their dependencies are satisfied. If Lens was absent, check that the plan leaves it uninstalled. Use the same Bash shell for the downgrade and checks:

```bash
sudo xbps-install -i -M -f -R "$previous" "${old[@]}"
for package in "${old[@]}"; do
    name=${package%-$previous_version}
    version=$(xbps-query -p pkgver "$name")
    printf '%s\n' "$version"
    [[ $version == "$package" ]]
done
sudo xbps-pkgdb -a
```

Package rollback leaves your user data in place. Favourites and settings that both versions know keep working. To get back the wallpaper history, monitor state and exact settings you had before 1.0.1, restore the backup **that you made before updating to 1.0.1**, before you start Skwd. It is not the newest one if you made another just now. The names hold the date and time:

```sh
ls ~/skwd-backup-*.tar.gz
```

Put the name you chose in place of `BACKUP`:

```sh
python3 ~/skwd-data.py restore ~/BACKUP
```

The directories, and any links that lead to them, must be as they were when you made the backup. Otherwise the helper says what differs and changes nothing. It also changes nothing if it can tell that one of them has another use now, for example if your settings name your old cache folder as a wallpaper folder. It cannot notice every new use, so look at those directories yourself first. In particular, it reads a wallpaper folder written without `/` or `~` at the start as a folder in your home, but Skwd may look for it elsewhere. If you confirmed directories with `--mine` for the backup, do it again here, after `restore` and the file name. The helper returns every directory to its original place and keeps the present data beside it, under a name that ends in `.before-restore-` and the date.

The repository still offers the newer version, so the next `xbps-install -Su` would install it again. To stay on the old one, hold the packages, adding `skwd-lens-local` if you have it:

```sh
sudo xbps-pkgdb -m hold skwd-wall-v2-local skwd-deck-local skwd-paper-local
```

To accept updates again, use `-m unhold` with the same names. If a version was withdrawn, first check that the corrected one is really on offer. With native XBPS, this reads the repository itself and not the copy on your disk:

```sh
xbps-query -M -R -p pkgver skwd-wall-v2-local
```

With the authenticated channel, synchronize without errors first, and then check:

```sh
sudo xbps-query -R -p pkgver skwd-wall-v2-local
```

If older packages need unsupported system library versions, recover from a known-good system or VM snapshot.

## Troubleshooting

- **Trust or integrity check fails:** Stop before installation. Recheck the production fingerprints independently and download the exact versioned snapshot again.
- **A system library is missing:** Inspect the XBPS dry run and resolve the dependency from a trusted official Void repository. Keep the installed Skwd packages at the same revision.
- **Wall opens without a catalogue:** Run `skwd-helm list --json` in the same graphical session as Deck. Check that the daemon and picker use the same user and session. Keep one daemon per session.
- **A record is missing after the update to 1.0.1:** Deck takes the newest copy of each record and deletes none: every file that it found stays in its place under another name. Look for files with `.superseded-` in their name in Skwd's cache and state directories.
- **Wall fails to open its surface:** Check your Wayland session and working Vulkan driver. The verified graphical coverage is Niri/Wayland with NVIDIA RTX 4060 Ti.
- **Report a Void packaging issue:** Include package versions, XBPS version, compositor, GPU and driver, and the failing command. Redact credentials and personal paths. [Issue tracker](https://github.com/SirOtter0/skwd-void-repo/issues)

## Historical release attachment

The [original Spanish installation document](https://github.com/SirOtter0/skwd-void-repo/releases/download/xbps-beta29_2/BETA29-2-SIGNED-INSTALLATION.md) is preserved as released. Follow the [current installation guide](INSTALLATION.md) for new installations.
