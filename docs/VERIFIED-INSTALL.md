# Verified installation of Skwd-wall on Void Linux

Most users should follow the [native XBPS installation](INSTALLATION.md#install-with-native-xbps). Choose a method below if you need stronger verification:

- [Authenticated channel](#authenticated-installation): signed index and release freshness checks for routine updates.
- [Manual verification](#advanced-manual-verification): checks one versioned release directly, including its source archive.

## Authenticated installation

Use Bash on Void Linux x86_64 glibc. Use this method for signed index authentication and release freshness checks. If you already use the native repository, follow the [migration instructions](USERS.md#switching-repository-methods) before changing the repository configuration. Compare the helper's SHA-256 and the production key fingerprints listed below with a trusted reference independent of the download server. [Synchronization helper](../scripts/sync-channel.py)

```bash
set -euo pipefail
sudo xbps-install -S python3 curl openssl ca-certificates coreutils
stage=$(mktemp -d)
curl -q --fail --silent --show-error --location \
    --proto '=https' --proto-redir '=https' \
    'https://raw.githubusercontent.com/SirOtter0/skwd-void-repo/main/scripts/sync-channel.py' \
    --output "$stage/skwd-xbps-sync"
printf '%s  %s\n' '0dcf2c74b51083bd02343fff196f26073ce04055ff11ae279f0ddb105f38bf62' "$stage/skwd-xbps-sync" | sha256sum --strict -c -
cat "$stage/skwd-xbps-sync"
```

After reviewing the helper, use the same shell to register the repository.

```bash
sudo install -d /usr/local/sbin
sudo install -o root -g root -m 0755 "$stage/skwd-xbps-sync" /usr/local/sbin/skwd-xbps-sync
sudo /usr/local/sbin/skwd-xbps-sync --configure
```

Ask XBPS to load the already authenticated local repository. At the key prompt, confirm only if the fingerprint is `cb:49:33:d0:b1:e9:be:a6:3d:85:96:11:04:c4:50:e8` and matches your independent reference.

```sh
sudo xbps-install -i -R /var/lib/skwd-xbps/current -S
sudo xbps-install -n -R /var/lib/skwd-xbps/current skwd-wall-v2-local skwd-deck-local skwd-lens-local skwd-paper-local
```

If an earlier version is installed, [close Skwd and back up your data](USERS.md#update-from-beta29-to-101) now. Review the dry run, then install the four packages and check the package database.

```sh
sudo xbps-install -R /var/lib/skwd-xbps/current skwd-wall-v2-local skwd-deck-local skwd-lens-local skwd-paper-local
sudo xbps-pkgdb -a
```

The helper uses the production fingerprints listed in [Advanced manual verification](#advanced-manual-verification). It authenticates the signed channel and manifest, verifies the index and all four XBPS signatures, and registers the verified local snapshot. Subsequent runs preserve an identical configuration and refuse to replace a different one.

<a name="renew-the-helper"></a>

### Renew the helper once for 1.0.1

The helper installed with beta29_2 or beta29_3 accepts only beta version numbers. With the 1.0.1_1 channel it stops with `Invalid release version or tag` and keeps your installed version and snapshot. Nothing is lost, but you receive no Skwd updates until you renew it.

Run the first block of [Authenticated installation](#authenticated-installation) again to download and check the new helper. Then, in the same shell, replace the old one:

```bash
sudo install -o root -g root -m 0755 "$stage/skwd-xbps-sync" /usr/local/sbin/skwd-xbps-sync
```

This changes no package. Before the update itself, [close Skwd and back up your data](USERS.md#update-from-beta29-to-101). Then [synchronize and update](#updating-the-authenticated-channel).

The repository registration, the accepted key and the earlier snapshots stay as they are. Native XBPS users do not need this step.

### Updating the authenticated channel

[Close Skwd and back up your data](USERS.md#installation-and-updates), and retain the previous verified snapshot. Synchronize Skwd before the usual Void update.

```sh
sudo /usr/local/sbin/skwd-xbps-sync && sudo xbps-install -Su
```

Running `xbps-install -Su` alone still updates Void and can install Skwd versions already staged locally. XBPS does not download or authenticate a new Skwd snapshot on its own. The sync step stages packages without installing them. Avoid running a separate XBPS transaction while synchronization is in progress. [Update and recovery procedures](USERS.md)

<a name="advanced-verified-installation"></a>

## Advanced manual verification

**If Skwd is already installed, close it before you install the packages below.** From beta29, [back up your data as well](USERS.md#update-from-beta29-to-101), steps 1 to 3. Programs of two versions do not work together.

Use Bash, XBPS, curl, OpenSSL and the Void CA bundle. The commands below use `sudo` for package operations. If you administer Void through a root shell, run the marked package commands there with the same verified absolute path. Use trusted official Void repositories to install missing tools:

```sh
sudo xbps-install -S bash curl openssl ca-certificates coreutils diffutils
```

Before downloading, compare both fingerprints with a reference you trust independently of the release download. The [historical production-key record](https://github.com/SirOtter0/skwd-void-repo/blob/97e727af21fe36479402102ea45757d16a672e93/review/production-key.json) records the values announced before release. Stop if either value differs.

| Fingerprint | Expected value |
|---|---|
| SHA-256 SPKI | `3860084bca30b2022dd851490ba2f920524feb1dd38b578f69252e0a76e9d987` |
| XBPS RSA fingerprint | `cb:49:33:d0:b1:e9:be:a6:3d:85:96:11:04:c4:50:e8` |

Open a Bash shell and run the following block as your normal user. It creates a fresh directory, follows HTTPS redirects, verifies the public key and signed manifest, and checks all sixteen manifest entries and four package signatures.

```bash
set -euo pipefail
repo='https://github.com/SirOtter0/skwd-void-repo/releases/download/xbps-1.0.1_1'
expected_spki='3860084bca30b2022dd851490ba2f920524feb1dd38b578f69252e0a76e9d987'
expected_xbps='cb:49:33:d0:b1:e9:be:a6:3d:85:96:11:04:c4:50:e8'
stage=$(mktemp -d)
cd "$stage"

get() {
    curl --fail --silent --show-error --location \
        --proto '=https' --proto-redir '=https' "$repo/$1" -o "$1"
}

for file in xbps-public.pem SHA256SUMS SHA256SUMS.sig; do get "$file"; done
actual=$(openssl pkey -pubin -in xbps-public.pem -outform DER | sha256sum)
[[ ${actual%% *} == "$expected_spki" ]]
openssl dgst -sha256 -verify xbps-public.pem -signature SHA256SUMS.sig SHA256SUMS

names=(skwd-wall-v2-local skwd-deck-local skwd-lens-local skwd-paper-local)
packages=()
files=(x86_64-repodata corresponding-source.tar.xz SOURCE-FILES.json SOURCE-RECEIPT.json LICENSE-INVENTORY.json RESOURCE-INVENTORY.json RELEASE-NOTES.md xbps-public.pem)
for name in "${names[@]}"; do
    packages+=("$name-1.0.1_1")
    file="$name-1.0.1_1.x86_64.xbps"
    files+=("$file" "$file.sig2")
done
printf '%s\n' "${files[@]}" | sort | diff -u - <(awk '{print $2}' SHA256SUMS | sort)
for file in "${files[@]}"; do get "$file"; done
sha256sum --strict -c SHA256SUMS
for package in "${packages[@]}"; do
    file="$package.x86_64.xbps"
    openssl dgst -sha256 -verify xbps-public.pem -signature "$file.sig2" "$file"
done
xbps-query -i -v -R --repository "$stage" -L | grep -F "$expected_xbps"
printf 'Verified local repository: %s\n' "$stage"
```

In the **same shell**, review the transaction first:

```bash
sudo xbps-install -i -M -n -R "$stage" "${packages[@]}"
```

Proceed if it selects the four exact 1.0.1_1 packages and leaves unrelated packages alone. If a dependency is missing, resolve it separately from trusted official Void repositories and repeat the dry run. For example, if the plan reports that `libdav1d` or `DirectXShaderCompiler` is missing or too old, review `sudo xbps-install -S -n libdav1d DirectXShaderCompiler` and install it from your official Void repository before retrying. Keep the authenticated snapshot for future recovery. [Full user guide](USERS.md)

```bash
sudo xbps-install -i -M -R "$stage" "${packages[@]}"
for name in "${names[@]}"; do
    version=$(xbps-query -p pkgver "$name")
    printf '%s\n' "$version"
    [[ $version == "$name-1.0.1_1" ]]
done
sudo xbps-pkgdb -a
```
