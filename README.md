# Free-VPN

**DISCLAIMER: this system is not made for p2p/torrenting workloads**

## Summary / TLDR
Free-VPN turns a spare Arch Linux or Artix laptop or desktop into a dedicated VPN server for the devices in a building. Nobody uses the server itself; phones, laptops and desktops connect to it over WireGuard. It then sends their browsing out through **Tor**, so websites see a Tor exit instead of your home IP. Torrents go through **I2P**, from every connected computer, and everything else is blocked. Power the server on and it starts by itself. Connect a device and its traffic goes through the gateway.

The server has **no desktop**. It boots to the text console, where the admin logs in and sees a one-line status. There is nothing to maintain: once a week it upgrades itself (packages, then the newest Free-VPN) and reboots. To do it on the spot, type `upgrade`. No command needs `sudo` in front: each one asks for your password when it needs root.

The server does nothing else and **runs entirely from RAM**: `/etc`, `/usr`, `/opt`, `/var`, `/home` and `/root` are RAM overlays, so everything written while it runs (temporary files, caches, logs, login records, shell history and anything an intruder changes) is gone at every boot. Only the keys, the peers, the network settings, `~/.ssh` and the I2PSnark downloads stay on the disk. That leaves less on the SSD and wears it less. No package archive is ever kept.

It works with every init system Artix offers (systemd, OpenRC, runit, dinit, s6). Configuration is delivered from package directories that mirror `/`, with every file installed and then verified byte for byte.

It also tunes and hardens the host itself:
* server and laptop kernel settings, a TLP power profile for laptops and a GRUB configuration with kernel hardening
* [Linux-Hardening-Script](https://github.com/Michael-Sebero/Linux-Hardening-Script), pulled during install. It runs as-is when it suits a VPN server; otherwise Free-VPN runs its own edition of it.
* **no Bluetooth, no microphone and no camera at all**
* **quantum-resistant encryption** where it can be had: WireGuard with a preshared key for every peer, SSH with hybrid ML-KEM key exchange and no RSA anywhere

```
 desktop / phone / friend ──WireGuard──► gateway ──(bridge)──► Tor ──► websites (see a Tor exit IP)
       │                                    │
       └ Tor Browser, per-site circuits ────┤
                                            └──► I2P ──► I2P torrents (any device), .i2p sites
          everything else (UDP, other ports, public BitTorrent, the home LAN): refused
```

## What it hides and what it does not
| | Who can see it |
|:--|:--|
| Your home IP address | **Hidden** from websites and services, which see a Tor exit relay |
| The sites you visit | Hidden from your ISP; the **Tor exit relay** sees the destination (use HTTPS) |
| That you use Tor | Visible to your ISP, unless you turn on **bridges**; then your ISP sees obfuscated traffic to one bridge |
| That you use I2P | Visible to your ISP (bridges cannot hide I2P); turn I2P off (`I2P_ENABLED=0`) if that matters |
| DNS lookups | Answered by Tor, whatever resolver a device is set to; never sent to the ISP or router |
| Your visits linked across sites | Tor Browser through the gateway gets **separate Tor circuits for every site** and Tor Browser's anti-fingerprinting; other apps share circuits per device |
| One client's activity vs another's | Each VPN client gets its own Tor circuits (`IsolateClientAddr`) and cannot reach the others |
| VPN clients' real IPs | Kept only in kernel memory while connected; never logged or printed |
| Who in the building did what | Everyone's Tor traffic leaves through the one gateway: the ISP sees one stream of Tor (or bridge) traffic, not who sent it |
| The server itself | Only its upgrades (through Tor), Tor and I2P may go online; every other account on it has no network at all |

**Compared with a commercial VPN:** only TCP to web ports (80, 443, 8080, 8443 by default) is carried, because Tor carries TCP only. UDP is refused: QUIC (browsers fall back to TCP), games, voice calls. Expect Tor speeds and some sites block or CAPTCHA Tor exits. Public BitTorrent is **blocked, not sent through Tor**: its random ports and UDP are refused and a plain BitTorrent handshake inside a web-port connection is cut off. Torrents go through I2P instead (see [Torrents](#torrents-and-i2p-sites)).

## How it compares with Mullvad
Scores out of 10, for a standard Mullvad subscription and for this gateway as it is meant to run: **a dedicated server in the building that nobody browses on, clients on the building's LAN, Tor Browser on the devices, bridges on and I2P off if the ISP must not see I2P**.

| | Gateway | Mullvad | Why |
|:--|:--:|:--:|:--|
| Hiding your IP from websites | **9** | 7 | Tor's 3 relays: none sees both you and the site. Mullvad's one server sees both and promises not to log. |
| Sites can't link your visits | **8** | 7 | Tor Browser through the gateway: per-site Tor circuits plus Tor Browser's anti-fingerprinting. Mullvad Browser has the anti-fingerprinting, not the per-site exits. |
| Hidden from your ISP | 8 | 8 | With bridges, your ISP sees obfuscated traffic to one bridge. With I2P on, it can see I2P use (6). |
| Traffic analysis | 7 | 7 | Tor's padding and 3 hops, with the whole building's traffic mixed through one gateway, vs Mullvad's DAITA and optional multihop. |
| Leak protection | 9 | 9 | Two firewall checks on every packet; tested in a simulated network (83 checks). Not yet tested on real hardware. |
| Updates and attack surface | 8 | **9** | A dedicated server with no browsing, where only its upgrades, Tor and I2P may go online. Weekly signed upgrades through Tor, a hardened kernel and I2P with no privileges. It still runs Java. |
| Device seizure | 6 (8 with LUKS) | **9** | Client keys, logs and state are in RAM, with no disk swap, plus `freevpn wipe`. So are temporary files, caches, login records and shell history. Without disk encryption, the server key and user list are on disk. In a shared building, physical access matters: lock the machine away and encrypt the disk. |
| Censorship and blocking | 8 | 8 | Snowflake, WebTunnel, obfs4 and meek bridges. WireGuard never leaves the building's network. |

**Privacy: Gateway 8, Mullvad 7**

**Security: Gateway 8, Mullvad 9**

As a building server, the gateway is ahead on privacy. Websites can't tell who anyone is, no company has to be trusted and the ISP can't tell which person in the building did what. Mullvad is still ahead on its track record and physical security. Two things close most of that gap: running it on real hardware until it is proven and installing on an encrypted disk (LUKS with TPM2 auto-unlock) in a locked room.

## How it works

### Network and system (Phase 1)
* Ethernet with a **static address** in a NetworkManager profile (`freevpn-lan`): connects at boot and retries forever. Wake-on-LAN is on and IPv6 is off.
* Wi-Fi and mobile radios are blocked, so traffic can only use the Ethernet cable.
* **Bluetooth is removed, not just switched off**:
  * the bluez packages and the Bluetooth service are uninstalled
  * no Bluetooth kernel module can load, for a built-in radio or a USB dongle (`modprobe.d/90-freevpn-no-bluetooth.conf`)
* **The microphone and camera are removed** the same way, built in or plugged in:
  * the audio servers (PipeWire, PulseAudio) and camera tools are uninstalled
  * the sound and video-capture cores (`soundcore`, `snd`, `videodev`) cannot load, so no microphone or camera driver can (`modprobe.d/90-freevpn-no-mic-camera.conf`, and `module_blacklist` on the kernel line)
  * after phase 3, the kernel command line blocks it too (`module_blacklist=`)
* **Kernel settings**, layered so the right one wins:
  * `70-freevpn-laptop.conf`: laptop settings, on laptops only
  * `80-freevpn-server.conf`: server settings on every host (BBR, large network buffers, auto-reboot 20 s after a kernel panic)
  * `90-freevpn.conf`: applied last. It overrides the values above that would weaken privacy or hardening: SysRq off, TCP timestamps off, strict reverse-path filtering, no martian logging. The watchdog re-applies all three every 5 minutes, in case another tool changes them.
* **On laptops, a TLP power profile** (`/etc/tlp.conf`), with Wake-on-LAN kept on and radios off at every start:
  * battery held between 75% and 85%, ideal for a laptop that is always plugged in
  * the Ethernet adapter is kept out of power saving (`/etc/tlp.d/90-freevpn.conf`)
* **Stays awake**: lid close ignored and suspend/hibernate disabled (systemd-logind or elogind). On battery, the watchdog shuts down cleanly at 5% instead of the battery dying.
* **The power button shuts the server down**, quickly and cleanly, on every init system. The `freevpn-powerkey` service reads the power key itself (the ACPI button and any keyboard with one), so it works without logind too; logind and elogind are also set to power off, even while something holds an inhibitor. Services stop within 20 seconds at most and nothing in RAM is written back, so it is quick.
* **`shutdown`** does the same from the console: type it, enter your password and the server powers off, whatever the init system (`systemctl poweroff`, `openrc-shutdown`, `runit-init 0`, `dinitctl shutdown` or `s6-linux-init-shutdown`, falling back to `poweroff`). Programs that call `shutdown` with options still get the system's own.
* **Power-on after a power cut** is a firmware setting. The installer tells laptops from desktops and prints where to find it:
  * desktops: "Restore on AC Power Loss"
  * laptops: "Power on with AC attach", where the battery also bridges short cuts like a UPS
* **Boots to the text console**: display managers are disabled for the next boot (not stopped, so a desktop session you run the installer from survives).
* The systemd journal is kept in RAM (`Storage=volatile`).

### Software (Phase 2)
* **WireGuard** server (`freevpn` interface, UDP 51820). Each client has its own key and preshared key. The preshared key is mixed into every handshake, so a tunnel recorded today cannot be decrypted by a future quantum computer that breaks Curve25519. The client installer refuses a client file without one and `verify` fails any peer without one.
* **Tor** with a transparent proxy (TransPort) and DNS (DNSPort) on the VPN address. `.onion` names work transparently for every client.
* **Tor Browser port**: Tor's SOCKS port on the VPN address with `IsolateSOCKSAuth`, so each Tor Browser site gets its own circuits. Only **admin** and **`--tor-browser`** peers may use it, because a SOCKS port can carry any TCP, BitTorrent included.
* **Bridges**: obfs4, WebTunnel, meek and Snowflake through `lyrebird`. The installer takes it, with the built-in bridge list, from the Tor Project's **tor-expert-bundle**, after checking the bundle's signature against the Tor Browser Developers key. Arch's repos don't package these transports and the AUR package named `lyrebird` is an unrelated voice changer. The firewall opens only what a transport needs:
  * WebTunnel, meek and Snowflake: DNS to the router, for the `tor` user only.
  * Snowflake: also UDP, for the `tor` user only.
* **Java I2P** with **I2PSnark** (optional). The installer builds it from the signed upstream source into `/opt/i2p`, with no AUR helper. The router console, I2PSnark, the I2P HTTP proxy (for `.i2p` sites) and the SAM bridge (for torrent clients) listen only on loopback and the VPN address. The HTTP proxy has no clearnet outproxy, because clearnet goes through Tor. The console needs a password.

### Firewall, leaks and hardening (Phase 3)
* **The gateway never routes packets** (`ip_forward = 0`). Client traffic is redirected *into* Tor or I2P on the gateway itself, so nothing can be forwarded around them, even with the firewall gone.
* nftables (`/etc/freevpn/nftables/gateway.nft`) steers each client packet:
  * DNS to any server goes to Tor DNS.
  * TCP to web ports goes into Tor. Onion addresses reach Tor on any port.
  * The I2P proxy and the I2P SAM bridge (torrent clients) are open to every client. Tor's SOCKS port is open to Tor Browser peers. The I2P console, I2PSnark and SSH are open to admin peers only.
  * Everything else is refused at once with a TCP reset or ICMP, so apps fail fast instead of hanging. That includes UDP, other ports, BitTorrent handshakes, the home LAN and other clients.
* **The server's own traffic**:
  * Only the `tor` user may reach Tor relays (TCP) and only the `i2p` user may reach I2P peers.
  * Root and pacman's download user (`alpm`) have their DNS answered by Tor and their web TCP sent through Tor, for upgrades.
  * Every other account on the server is refused outright, since nobody browses on it. `verify` also flags any desktop session or browser installed there as needless attack surface.
* **Nothing outside the room's network can connect to the server.** There is no remote access:
  * WireGuard answers only devices on the LAN (and further private networks of the building listed in `WG_ALLOW_FROM`), never the internet. Clients always dial the server's LAN address and there is no setting for a public one.
  * Connections from the router itself are refused too, so a port forward or NAT loopback on the router cannot reach the server.
  * SSH answers only admin devices through WireGuard and the LAN addresses in `LAN_SSH_FROM` (never the router).
  * I2P runs in hidden mode and takes no incoming connections; UPnP is off, so nothing asks the router to open a port. Torrents still work, a little slower.
  * Everything else that arrives from outside the LAN is dropped and counted (`remote_refused`).
* **Two walls**: every outgoing packet is checked in the output hook (by program), then again in postrouting, against the interface it really leaves on. Nothing redirected or rerouted can slip onto the LAN.
* IPv6 is dropped in both directions.
* **Kernel hardening**:
  * kernel pointers and `dmesg` hidden
  * no unprivileged BPF, user namespaces, userfaultfd or io_uring
  * no ptrace of other processes, no kexec, no SysRq
  * protected links and FIFOs, SYN cookies
* Unused network protocols (DCCP, SCTP, RDS, TIPC and others) and FireWire cannot be loaded.
* **Kernel command line**: Free-VPN's `/etc/default/grub` (with the AppArmor, Landlock, lockdown, Yama and BPF security modules), plus its kernel hardening in `/etc/default/grub.freevpn`:
  * `module_blacklist=bluetooth,...`
  * `init_on_alloc=1 init_on_free=1`: freed memory, keys and client state included, is zeroed
  * strict DMA protection: `iommu.passthrough=0 iommu.strict=1` (an `iommu=pt` is replaced), which matters on a machine others in the building can touch
  * `slab_nomerge randomize_kstack_offset=on vsyscall=none debugfs=off hibernate=no`
  * `lockdown=integrity`, only when the machine has no unsigned (DKMS) modules, since lockdown would stop them loading

  Before its file replaces yours, the installer carries this machine's boot parameters (disk encryption, root, LVM/RAID, resume, btrfs subvolume) into `/etc/default/grub.local`, merging btrfs options into the `rootflags` it ships. It keeps backups and checks the generated `grub.cfg` before using it and adds a 2-second boot menu, so a failing option can be undone at the keyboard. Without GRUB, it prints the parameters to add to your boot loader yourself.
* **[Linux-Hardening-Script](https://github.com/Michael-Sebero/Linux-Hardening-Script)**: the installer pulls the original from GitHub (through Tor, with retries) and checks it for anything **too harsh for a VPN server**:
  * an iptables firewall that drops all input. A packet must pass every firewall, so this drops WireGuard and every client.
  * a syslog daemon or `auditd`, which write logs to `/var/log`
  * SSH `LogLevel VERBOSE`, which logs every login's key fingerprint and client address

  If the original has none of these, it runs as-is. Today's original (`a666ac6`) has all three, so the installer runs **Free-VPN's edition** instead (`freevpn-root-hardening`, installed as `/usr/local/bin/hardening-script`). The edition also runs if the download fails.
  * The edition runs every other step of the original unchanged: rare filesystems and protocols blocked, core dumps off, umask 027, idle logout, login.defs, faillock, su limited to wheel, yescrypt, password quality, shells, home permissions, cron/at lists, DHCP and mDNS privacy, SSH algorithms, banners, legacy daemons, file permissions, AIDE.
  * It differs only in the three points above: no firewall (Free-VPN's nftables is in charge), no logging daemons, SSH at `INFO`. Its banner also drops the claim that connections are logged and AIDE ignores the files Free-VPN regenerates.
  * Each change is marked `Free-VPN:` in the file, which keeps the original's MIT license. The tests check that every line it drops from the original is one of these intended changes.
  * If the original later runs anyway, Free-VPN's accept rules on top of its firewall keep the VPN working. The watchdog re-adds them within seconds and the same rules cover UFW. `verify` warns if a syslog daemon or `auditd` gets enabled.
  * Free-VPN's SSH drop-in is named `05-freevpn.conf` so it wins over the script's `10-hardening.conf`.
* I2P runs with no Linux capabilities and no way to gain any. Tor locks its memory.
* SSH, if installed, accepts keys only, with no root login. **It is quantum-resistant and uses no RSA**:
  * key exchange only through `mlkem768x25519-sha256` or `sntrup761x25519-sha512` (ML-KEM or NTRU Prime, each combined with X25519), so a recorded session stays secret
  * an Ed25519 host key only (the RSA and ECDSA ones are deleted) and Ed25519 user keys only
  * 256-bit ciphers (ChaCha20-Poly1305, AES-256-GCM)

  OpenSSH has no quantum-resistant signatures yet; a signature only has to hold while you connect, so a future quantum computer can't use a recorded one.
* Swap on disk is turned off (the installer asks first). zram, compressed swap in RAM, replaces it.
* **The whole server runs from RAM from the next boot on** (see [RAM only](#ram-only)).
* The installer warns if the disk isn't encrypted.

### Automation and upgrades (Phase 4)
* Services: `freevpn-overlay` (enabled for the next boot) and `freevpn-firewall` (before the network), `freevpn-wireguard`, `freevpn-tor`, `freevpn-i2p`, `freevpn-watchdog` and `freevpn-powerkey`. Each init system supervises and restarts them.
* If the firewall can't load, WireGuard, Tor and I2P refuse to start (fail closed). With bridges set, Tor refuses to connect without its transport.
* **Recovery**: a NetworkManager hook reacts when the link comes back. The watchdog then:
  * reloads the firewall if it disappears and resets `ip_forward`/IPv6
  * brings WireGuard back
  * asks Tor for new circuits after an outage
  * restarts Tor if it is stuck bootstrapping and I2P if its console stops answering
  * corrects the clock through Tor every 6 hours
  * once after every boot, when Tor is up, runs `verify`'s checks; the login status line shows any that fail
* **Upgrades: `upgrade`**. Type it, or let it run by itself once a week at 4:00 (`AUTO_REBOOT_HOUR`). A server that was off at that hour catches up at any hour once 8 days have passed. It takes no options and both ways do the same thing, all through Tor:
  1. **Packages**: `pacman -Syu`, keyring first. Mirrors must use ports 80, 443, 8080 or 8443. Then I2P is rebuilt when a new signed release is out and the signed bridge transports are refreshed. If this step fails, the upgrade stops here, with no sync and no reboot, because a half-finished pacman run might not boot. The weekly run tries again 6 hours later.
  2. **Free-VPN**: the newest commit of `FREEVPN_REPO` (default `https://github.com/Michael-Sebero/Free-VPN`) is cloned into RAM. Its own `files/freevpn-installer/sync` does the installing, so new versions can change how they install. Sync asks nothing and:
     * reinstalls every file and re-renders the configs
     * removes files an earlier version installed under a name this one no longer uses
     * loads the new firewall (atomically), so a ruleset that will not load shows up before the reboot
     * re-runs the hardening script and refreshes GRUB, if phase 3 installed it
     * removes Bluetooth, the microphone and the camera again if a package brought them back
     * enables every service and restarts none: the reboot starts them all with the new files

     `gateway.conf`, the users and the keys are never touched. Local changes belong there or in drop-ins (`/etc/default/grub.local`, `/etc/tlp.d/`), because files Free-VPN ships are replaced at every sync. If the repository can't be reached, the packages are still updated and the installed Free-VPN keeps running.
  3. **No package archive is kept**: the upgrade runs with the RAM overlay out of its way, so what it installs reaches the disk, and pacman downloads into a tmpfs only the upgrade sees. Archives an earlier version left on the disk are deleted.
  4. **Reboot**, after `Upgrade complete. Rebooting in 3 seconds...`. Everything comes back on the new kernel and the new files. Once Tor is up, the watchdog runs `verify`'s checks and the login status line shows any that fail, along with any problem with the last upgrade.

  On systemd the weekly run gets its own transient unit, so the watchdog restarting can't kill it mid-`pacman`.

### RAM only
* These all live in `/run/freevpn`, a tmpfs mounted with `noswap` (Linux 6.4+), so they never reach the SSD:
  * Tor's state
  * I2P's router state
  * every log
  * **the client configuration files, which hold the clients' private keys**
* Tor also locks its memory (`DisableAllSwap`) and core dumps are off.
* After a reboot, a lost client file is replaced with `freevpn peer rekey NAME`.
* **Trade-off:** a new Tor entry guard and I2P identity after each restart. Set `TOR_STATE_IN_RAM=0` / `I2P_STATE_IN_RAM=0` in `gateway.conf` to keep them on disk instead.
* Torrent downloads are user files and are kept on disk in `I2PSNARK_DIR` (`/srv/freevpn/i2psnark`).
* `verify` warns if disk swap could still page memory to the SSD.

**The overlay** (`/usr/local/bin/overlay`, run at boot by the `freevpn-overlay` service) runs the whole server from RAM. The server does nothing but host, so it needs little RAM and nothing on it has to survive a reboot except its keys and settings:
* `/etc`, `/usr`, `/opt`, `/var`, `/home` and `/root` are RAM overlays that are **never written back**. The disk copies are read as they are. Whatever is written there lives in RAM and is gone at the next boot, including anything an intruder changes or installs.
* `/tmp`, `/var/tmp` and `/var/cache` are tmpfs (`nosuid,nodev`) on top, empty at every boot. pacman's download cache is among them, so no package archive is kept.
* **Kept on the disk** (bound through the overlay), so they survive reboots:
  * `/etc/freevpn`: settings, keys and peers. `freevpn peer add` and `freevpn wipe` act on the disk itself.
  * `/etc/wireguard`, `/etc/NetworkManager/system-connections`, `/etc/tlp.d` and `/var/lib/freevpn` (upgrade state)
  * **every `~/.ssh`**. Root and every user get one before the overlay starts.
* **Not overlaid**: `/boot` and `/srv`, which holds served data such as the I2PSnark downloads.
* **The installer and `upgrade` write to the disk.** They run in a private mount namespace without the RAM mounts (`overlay ondisk`) and end with a reboot, which starts the server from what they installed. The installer turns the overlay on for the next boot, so the first install reaches the disk too.
* `passwd` saves the new password to the disk as well. Anything else changed or installed by hand lasts until the next boot.
* Every 30 seconds, files in the tmpfs mounts that are older than 5 minutes and that nothing has open are deleted.
* Stopping the service leaves the RAM mounts in place until power-off, so the disk copies never reappear under the running system.
* `overlay status` shows what is in RAM and what stays on the disk. The overlay is free software under the GPLv3 (`/usr/local/share/licenses/overlay/`).

On the desktop, `freevpn-browser` runs everything from a fresh directory in `/run/freevpn-ram`, a noswap tmpfs that is deleted when the browser closes:
* the program itself, including a RAM copy of Tor Browser
* the profile, cache, cookies and history
* every dotfile the browser or its toolkit writes

## Feature coverage

<div align="center">

| Feature | systemd | OpenRC | runit | dinit | s6 |
|:--|:---:|:---:|:---:|:---:|:---:|
| **Static Ethernet, auto start** | ✅ | ✅ | ✅ | ✅ | ✅ |
| **Lid ignored, no suspend** | ✅ | ✅ | ✅ | ✅ | ✅ |
| **WireGuard server** | ✅ | ✅ | ✅ | ✅ | ✅ |
| **Tor transparent proxy + DNS + bridges** | ✅ | ✅ | ✅ | ✅ | ✅ |
| **Tor Browser through the gateway** | ✅ | ✅ | ✅ | ✅ | ✅ |
| **I2P + I2PSnark** | ✅ | ✅ | ✅ | ✅ | ✅ |
| **Firewall before the network** | ✅ | ✅ | runs in parallel | ✅ | runs in parallel |
| **Supervised restart** | ✅ | ✅ | ✅ | ✅ | ✅ |
| **Logs in RAM** | ✅ | ✅ | ✅ | ✅ | ✅ |
| **The whole server runs from RAM** | ✅ | ✅ | ✅ | ✅ | ✅ |
| **Weekly signed upgrades, then a reboot** | ✅ | ✅ | ✅ | ✅ | ✅ |
| **Desktop client + kill switch** | ✅ | ✅ | ✅ | ✅ | ✅ |
| **Kernel settings, TLP (laptops), GRUB hardening** | ✅ | ✅ | ✅ | ✅ | ✅ |
| **Linux-Hardening-Script** | ✅ | ✅ | ✅ | ✅ | ✅ |
| **No Bluetooth** | ✅ | ✅ | ✅ | ✅ | ✅ |

</div>

\* runit and s6 have no "before the network" ordering. WireGuard, Tor and I2P still wait for the firewall and nothing is forwarded meanwhile.
\*\* The gateway's services log to `/run/freevpn` and `/var` is a RAM overlay, so anything else that logs there writes to RAM too.

## Install
No command here needs `sudo`. When one needs root it asks for your password and runs again as root: through `doas` when it is set up, otherwise `sudo`, otherwise `su` (root's password).

There are two installers and neither takes options, so there is nothing to get wrong: `installer` for the server and `client-installer` for a computer that connects through it.

### The server
Plug in the Ethernet cable, then on the server:
```bash
git clone https://github.com/Michael-Sebero/Free-VPN
cd Free-VPN
./installer
```
It asks only what the server is:
```
Select a Free-VPN Server
1. DESKTOP
2. LAPTOP
```
A laptop also gets the laptop kernel settings, the TLP power profile (battery held at 75-85%) and a clean shutdown when the battery runs low. The choice is remembered for every upgrade.

It then runs the four phases in order (network and power; WireGuard, Tor and I2P; firewall and hardening; automatic start and upgrades) and checks each one with `verify` before the next. If a check fails it stops; fix the problem and run `./installer` again. Running it again on an installed server first asks whether to keep its network settings.

Phase 1 asks for:
* which network interface connects to the router, if there is more than one
* the static address (pick one outside your router's DHCP range) and the router's address
* bridges: `none` (the default), `snowflake` needs no setup; `custom` with a private obfs4 or WebTunnel bridge from <https://bridges.torproject.org> hides Tor best
* I2P on or off
* weekly automatic upgrades on or off

Phase 2 asks for the name of the first client (an admin device, `desktop` by default) and prints the I2P console password once. Phase 3 asks before it turns off swap on disk and before it installs the GRUB settings.

**Move the client file to its device before you reboot** (it only exists in RAM). Then reboot: from then on the server runs from RAM. Run `./verify` to confirm everything comes up by itself:
```bash
freevpn peer show desktop > /path/to/usb-stick/freevpn-desktop.conf
```

### Your desktop or laptop (Arch or Artix)
Plug in the USB stick with the client file, clone this repository and run:
```bash
./client-installer
```
It finds `freevpn-*.conf` on USB sticks, in the repository folder and in your home folder (and asks which one if there are several). It installs the tunnel, a **kill switch** and automatic connection at boot. While the kill switch is on, only the tunnel can leave the computer, every DNS query goes through it to Tor and the local network is unreachable. If the tunnel drops, nothing leaks. Once installed, it deletes the client file, since it holds the computer's private key. A client file without a preshared key is refused.

It also installs **qBittorrent**, set to torrent through I2P only (see [Torrents](#torrents-and-i2p-sites)). For admin and `--tor-browser` devices, it also downloads **Tor Browser** and verifies its signature. Then `freevpn-browser` starts Tor Browser from RAM through the gateway's Tor. Without it, `freevpn-browser` falls back to Mullvad Browser, LibreWolf, Firefox, Chromium or Brave.

Run `./client-installer` again to install a new client file (1. UPDATE) or to remove the client (2. REMOVE). Other commands:
* `freevpn-client status`
* `freevpn-client off --yes` to deliberately go direct (`freevpn-client on` to reconnect)

### Phones and other people
```bash
freevpn peer add alice                 # a normal client (transparent Tor only)
freevpn peer add laptop --admin        # also the I2P console, I2PSnark, SSH and Tor Browser
freevpn peer add bob --tor-browser     # may use Tor Browser through the gateway
freevpn peer show alice --qr           # scan with the WireGuard app
freevpn peer rekey alice               # new keys (her old configuration stops working)
freevpn peer remove alice              # her key stops working at once
```
Phone clients tunnel IPv6 too (`::/0`), so IPv6 can't leak around the VPN. In the WireGuard app, turn on *Block connections without VPN* (Android: Always-on VPN), which is the phone's kill switch. Tor Browser for Android can't use the gateway's SOCKS port, so on phones browse with a normal browser, which uses the transparent Tor.

**Several networks in the building:** if devices sit on other private subnets or VLANs routed to the gateway's LAN, list them: `WG_ALLOW_FROM="192.168.20.0/24"` in `/etc/freevpn/gateway.conf`, then run `freevpn apply`. Public networks are refused.

**From outside the building:** not possible, by design. A device has to be in the room, on its network, to connect.

### Bridges
```bash
freevpn bridges                        # what is in use
freevpn bridges use snowflake          # or obfs4 / meek (built in), none
freevpn bridges add 'obfs4 203.0.113.7:443 FINGERPRINT cert=... iat-mode=0'   # your own (custom)
freevpn bridges clear
```

### Torrents and .i2p sites
Every connected device can torrent, safely: only through I2P, never public BitTorrent.
* **On a desktop or laptop set up with `client-installer`**: it installs **qBittorrent** and sets it to I2P only. It goes through the gateway's I2P (the SAM bridge at `10.66.66.1:7656`), with mixed mode, DHT, peer exchange and local discovery off. Open torrents or magnet links from I2P sites (`.i2p`, such as the trackers listed in I2PSnark) and the files land in your own `~/Downloads`.
* **On other devices**: any torrent client with I2P support can use the same SAM bridge, `10.66.66.1:7656` (in qBittorrent: Advanced, then I2P, with mixed mode off).
* **What the other side sees**: other peers see an I2P destination, never your device, the gateway or the building's address. Your ISP sees I2P traffic from the gateway and nothing about which torrents.
* **Why a mistake cannot expose you**: the gateway refuses public BitTorrent (its ports, its UDP and its handshake, even inside a web connection), the kill switch blocks anything outside the tunnel and the SAM bridge only reaches I2P. A client left in mixed mode or with DHT on simply finds no public peers.
* **I2PSnark** (admin devices): `http://10.66.66.1:7657/i2psnark/`, with the password from phase 2, keeps downloads on the gateway in `/srv/freevpn/i2psnark`. Reset the password with `freevpn console-password`.
* **`.i2p` sites**: `freevpn-browser` (when it is not Tor Browser) routes `*.i2p` to the gateway's I2P proxy automatically. Other browsers can use the proxy `10.66.66.1:4444`.
* **Expect it to be slow**: I2P is a hidden network with few seeders, and the gateway shares its I2P bandwidth (`I2P_BW_IN`/`I2P_BW_OUT`) between everyone. I2P needs 10 to 15 minutes after a start before torrents and `.i2p` sites work well.
* Downloaded files can still carry malware, I2P or not: only open what you trust.

### In an emergency
```bash
freevpn wipe --yes
```
This stops everything and destroys the WireGuard keys, every user, the I2P login, the bridges and all RAM state, then powers off. On an SSD, overwritten files can survive in spare flash cells, so only full-disk encryption makes them truly unreadable.

## Verification
`verify` tests that each part actually works, not just that it is installed. It checks:
* **Your IP is hidden**: check.torproject.org must see a Tor exit.
* **No DNS leaks**: it queries outside resolvers and the router for an `.onion` name, which only Tor can answer.
* **Bridges in use**: and, for obfs4 and plain bridges, that every Tor connection goes to a configured bridge.
* **Blocked traffic stays blocked**: UDP, non-web ports, IPv6 and the LAN.
* **A real server**: other accounts on the server are offline, WireGuard is LAN-only and no desktop session or browser is installed.
* **The host itself**:
  * the kernel settings and TLP (on laptops) are in place
  * **No Bluetooth**: no module loaded, no adapter, nothing can load one, no bluez
  * **No microphone or camera**: no sound or video module or device, nothing can load one, no audio server
  * the kernel booted with the hardening line, plus lockdown where applicable
  * Linux-Hardening-Script ran (the original or Free-VPN's edition and why), no logging daemon is enabled and any iptables firewall lets the VPN through
* **Access control**: admin-only and Tor Browser-only access.
* **Hardening**: kernel settings, module blacklist, SSH and disk encryption.
* **Quantum resistance**: every WireGuard peer has a preshared key, SSH allows only hybrid ML-KEM or NTRU Prime key exchange and no RSA, and Tor is built with an OpenSSL that offers quantum-resistant TLS to relays that support it.
* **RAM-only state**: including that no client private key is on disk.
* **RAM, not disk**: `/etc`, `/usr`, `/opt`, `/var`, `/home` and `/root` are RAM overlays and a test file written into each must not reach the disk. `/tmp`, `/var/tmp` and `/var/cache` are tmpfs. The keys, peers, upgrade state and every `~/.ssh` are on the disk and no package archive is stored.
* **Torrent connectivity**: the I2P torrent tracker must answer through I2P.
* **Upgrades and boot start**: the last upgrade's age and result and that every service starts at boot.

The watchdog also runs these checks (all but `--active`) once after every boot and the login status line shows the result.
```bash
./verify                 # the whole gateway, or this computer as a VPN client
./verify --active        # also kill Tor, delete the firewall, drop WireGuard (or the client's tunnel) and check it recovers without leaking
```

The repository also has tests that run as a normal user in private namespaces, without touching your system:
```bash
tests/run-all
```
* `tests/netns-firewall-test` builds a gateway, a desktop, a phone, a router and a fake internet. It loads the real rendered firewall and kill switch, then probes every leak path, the Tor Browser permissions, each bridge mode, server-only lockdown, that only LAN devices can connect (not the internet, not the router, not I2P peers) and coexistence with Linux-Hardening-Script's firewall (74 checks).
* `tests/unit-test` covers rendering, the `freevpn` CLI (peers, rekey, bridges, wipe), I2P configuration, signature checking, file delivery, the kernel and power settings and their precedence, the GRUB merge, the hardening-script choice and edition, `upgrade` (order, failures, the reboot, downloads in RAM and no archive kept), the weekly timing, the checks after boot, the login status, the password prompt, the two option-free installers, the power button (real input events) and the clean shutdown on all five init systems, the microphone and camera block, the qBittorrent I2P settings, the quantum-resistant SSH settings (checked by this computer's `sshd`), the cleanup of renamed files and the init files. The RAM overlay runs for real in a private mount namespace: every mount, nothing written back, what stays on disk, `overlay ondisk`, stale-file cleanup, adoption after a restart and one daemon at a time (348 checks).

## Daily use (on the gateway)
Log in at the console (or over SSH from an admin device). Each login shows a status block like this, read from a file the watchdog keeps current, so it appears instantly:
```
Free-VPN  Tor 100%  |  3 devices connected  |  updated 2 days ago (Free-VPN 1a2b3c4)
          'upgrade' updates everything and reboots  |  'freevpn status' for details
```
A second line starting with `!` appears only when something needs attention: the firewall isn't loaded, the last upgrade had a problem or the checks after boot failed.
```bash
upgrade                      # everything, now: packages, then the newest Free-VPN, then a reboot
shutdown                     # power off now, cleanly (or press the power button)
freevpn status               # services, Tor, bridges, I2P, clients, firewall counters, upgrades, RAM
freevpn peer list            # clients, role, last handshake, traffic (never their IPs)
freevpn apply                # after editing /etc/freevpn/gateway.conf
freevpn restart tor          # or i2p, wireguard, firewall, watchdog, overlay, all
freevpn logs                 # RAM logs (freevpn and Tor)
overlay status               # what is in RAM: tmpfs mounts, overlays, what stays on disk
```

## Repository layout
Every file the installer writes lives in a package directory that mirrors `/`:

| Package | Phase | Contents |
|:--|:---:|:--|
| `freevpn-root-lib` | 1 | `/usr/local/lib/freevpn/common`: config, rendering, init-agnostic service control |
| `freevpn-root-base` | 1 | `freevpn`, `upgrade` and `shutdown`, `svc` service bodies, watchdog, `updates` (signed downloads), NetworkManager/logind/sleep/journald drop-ins, Bluetooth, microphone and camera module blocks, login status |
| `freevpn-root-server` | 1 | server kernel settings (`80-freevpn-server.conf`) |
| `freevpn-root-laptop` | 1 (laptops) | laptop kernel settings (`70-freevpn-laptop.conf`) and TLP profile (`/etc/tlp.conf`) |
| `freevpn-root-services` | 2 | Tor configuration |
| `freevpn-root-firewall` | 3 | nftables ruleset, kernel hardening (`90-freevpn.conf`), module blacklist, SSH drop-in |
| `freevpn-root-grub` | 3 | `/etc/default/grub`, sourcing `grub.local` and `grub.freevpn` |
| `freevpn-root-hardening` | 3 | Linux-Hardening-Script, Free-VPN edition (used when the original is too harsh) |
| `freevpn-root-overlay` | 3 | the RAM overlay (`/usr/local/bin/overlay`), `passwd` that saves to the disk and the GPLv3 license |
| `freevpn-root-automation` | 4 | NetworkManager recovery hook |
| `freevpn-init-<init>` | 2 to 4 | the gateway's systemd units, OpenRC scripts, runit/dinit/s6 services |
| `freevpn-root-client`, `freevpn-client-init-<init>` | client-installer | kill switch, tunnel service, `freevpn-client`, `freevpn-browser` |

The installer itself is in `files/freevpn-installer`: the phases and `sync`, which `upgrade` runs from the newest commit. No script has a `.sh` ending: run them as they are (`./installer`, `./client-installer`, `./verify`).

The init packages are generated from one service table by `tools/generate-init-packages`, so all five init systems run the same commands in the same order. Edit the table, not the generated files. Every service file only calls `/usr/local/lib/freevpn/svc` or `/usr/local/bin/overlay`, which hold the actual logic.

Generated, site-specific files (never edit them; change `/etc/freevpn/gateway.conf` and run `freevpn apply`):
* `/etc/freevpn/generated/*` (nftables variables and sets, Tor listeners and bridges)
* `/etc/wireguard/freevpn.conf`
* `/etc/resolv.conf`
* `/etc/NetworkManager/system-connections/freevpn-lan.nmconnection`
* client files in `/run/freevpn/clients/`
