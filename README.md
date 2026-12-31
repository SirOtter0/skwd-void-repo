<div align="center">

<img width="100%" alt="Skwd-wall v2 cover image" src="https://github.com/user-attachments/assets/2d95a1ae-ab01-433a-a21a-57d07a2ccc76" />

# Skwd-wall v2 for Void Linux

**Signed Void Linux packages for the [Skwd-wall](https://github.com/liixini/skwd-wall) wallpaper manager: images, videos and Wallpaper Engine scenes.**

![Void Linux x86_64 glibc](https://img.shields.io/badge/Void_Linux-x86__64_glibc-478061?style=for-the-badge&logo=voidlinux&logoColor=white)
![Wayland and Vulkan](https://img.shields.io/badge/Wayland-Vulkan-FFBC00?style=for-the-badge&logo=wayland&logoColor=black)
[![Release 1.0.1_1](https://img.shields.io/badge/release-1.0.1__1-6750A4?style=for-the-badge)](https://github.com/SirOtter0/skwd-void-repo/releases/tag/xbps-1.0.1_1)

[Install](#quick-installation) · [Run](#running-skwd-wall) · [User guide](docs/USERS.md) · [Issues](https://github.com/SirOtter0/skwd-void-repo/issues)

</div>

## See it in action

https://github.com/user-attachments/assets/46efe308-806d-466d-8834-3052134f00eb

**View modes**

<img width="100%" alt="Demo of the Skwd-wall picker view modes" src="https://github.com/user-attachments/assets/7d47df7b-1f8d-4654-9490-9e184df355e4" />

**Transitions**

<img width="50%" alt="Demo of the sand donut wallpaper transition" src="https://github.com/user-attachments/assets/700a5599-065d-4961-a5f5-d272c08f0ab7" /><img width="50%" alt="Demo of the photo wallpaper transitions" src="https://github.com/user-attachments/assets/5c082aa5-d946-4b7d-b613-488ee1afcb64" />

**Colour studio**

<img width="100%" alt="Demo of the Skwd-wall colour studio" src="https://github.com/user-attachments/assets/bf06fd2d-77b2-4acc-b28a-1f4b380c975d" />

<sub>Images and videos by [liixini](https://github.com/liixini/skwd-wall), from the upstream project.</sub>

<a name="installation"></a>

## Quick installation

You need Void Linux **x86_64 glibc** (`2.41_2` or newer) with runit, a Wayland session and Vulkan 1.3. The port was tested on Niri with an NVIDIA RTX 4060 Ti.

```sh
sudo sh -c 'set -C; printf "%s\n" "repository=https://sirotter0.github.io/skwd-void-repo" > /etc/xbps.d/30-skwd-void.conf' &&
sudo xbps-install -S skwd-wall-v2-local
```

> [!IMPORTANT]
> Accept the repository key only if its fingerprint is `cb:49:33:d0:b1:e9:be:a6:3d:85:96:11:04:c4:50:e8` and matches a [reference](https://github.com/SirOtter0/skwd-void-repo/blob/97e727af21fe36479402102ea45757d16a672e93/review/production-key.json) you trust independently of the download.

If the configuration file already exists, the first command stops without changing it. See the [installation guide](docs/INSTALLATION.md).

| Package | Role | Installed |
|---|---|---|
| `skwd-wall-v2-local` | Wallpaper picker | With the command above |
| `skwd-deck-local` | Background daemon | Automatically |
| `skwd-paper-local` | Wallpaper renderers | Automatically |
| `skwd-lens-local` | Semantic features | Optional: `sudo xbps-install skwd-lens-local` |

## Running Skwd-wall

As your regular user, start the daemon inside your Wayland session if it is not already running:

```sh
skwd-walld
```

Then open the picker from a second terminal:

```sh
skwd-wall-v2
```

The packages do not configure session startup.

## Updating

**If you come from beta29, [close Skwd and back up your data first](docs/USERS.md#update-from-beta29-to-101).** Close Skwd, update and start it again:

```sh
sudo xbps-install -Su
```

If you use the authenticated channel, [synchronize it first](docs/VERIFIED-INSTALL.md#updating-the-authenticated-channel).

<a name="authenticated-installation"></a>
<a name="advanced-manual-verification"></a>
<a name="advanced-verified-installation"></a>

## Verification and security

Native XBPS uses HTTPS and verifies package signatures. It does not check our signed manifest or protect against replayed older indexes. For those checks, use the [authenticated channel](docs/VERIFIED-INSTALL.md#authenticated-installation) or [verify a release manually](docs/VERIFIED-INSTALL.md#advanced-manual-verification). [Signing and trust model](docs/KEYS.md)

## More help

| I want to… | Go to |
|---|---|
| Fix a problem | [Troubleshooting](docs/USERS.md#troubleshooting) |
| Go back to an earlier version | [Rollback](docs/USERS.md#rollback) |
| Uninstall | [Uninstalling](docs/USERS.md#uninstalling) |
| Switch repository methods | [Migration](docs/USERS.md#switching-repository-methods) |
| Inspect the build | [Resource and security review](https://github.com/SirOtter0/skwd-wall/blob/release/1.0.1-candidate/docs/void/1.0.1-ASSETS.md) · [Signed sources](https://github.com/SirOtter0/skwd-void-repo/releases/download/xbps-1.0.1_1/corresponding-source.tar.xz) · [Port recipes](https://github.com/SirOtter0/skwd-wall/tree/release/1.0.1-candidate) |
| Check dependencies and licenses | [Signed inventory](https://github.com/SirOtter0/skwd-void-repo/releases/download/xbps-1.0.1_1/LICENSE-INVENTORY.json) |

---

Skwd-wall is developed by [liixini](https://github.com/liixini/skwd-wall). This independent Void port is maintained by **SirOtter0**. [Upstream handoff](https://github.com/SirOtter0/skwd-wall/blob/release/1.0.1-candidate/docs/void/UPSTREAM.md)
