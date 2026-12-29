# openajazz

Control **AJAZZ keyboards** without the Windows app: lighting effects, per-key RGB, key remaps, macros, music sync, sleep and battery. Works over the USB cable or the 2.4G dongle.

![the tui lighting tab with a live effect preview](https://raw.githubusercontent.com/shrey715/openajazz/main/docs/tui-lighting.svg)

> [!WARNING]
> Unofficial. Not affiliated with AJAZZ. The protocol was reverse engineered from the vendor's Windows driver, and the lighting, colours, per-key RGB and live frames have been confirmed on real keyboards. It only sends the settings packets the official app sends and never touches firmware. Use at your own risk; `openajazz factory-reset` puts the keyboard back to stock.

## Supported keyboards

| Keyboard | Wired | 2.4G dongle | Bluetooth |
|---|---|---|---|
| AK820 Max Plus (tri-mode RGB, USB ID `1a2c:a036`) | yes | yes | no (the keyboard doesn't expose settings over Bluetooth) |
| AK820 Pro family (USB ID `0c45:8009` or `0c45:800a`) | **experimental**, lighting only | no | no |
| Keyboards of AJAZZ's web driver (USB ID `0c45:xxxx`): AK820 MAX, AK980 MAX and PRO, AK680 MAX and V2, AK870MC, SK98, ALUX75 PRO, AK029, AK039, newer AK820s | **experimental**, effects; per-key colours on the AK820s | no | no |

AJAZZ sells different electronics under the same name, so go by the USB ID, not the box: some boards sold as "AK820 Max" or "Max Plus" belong to the second row. We don't own one, so that support is written from other people's tested work (see [credits](#credits)) and hasn't been tried by us on a real keyboard. It covers effects, per-key colours, live preview and music sync; remaps, macros, settings, the screen and the clock aren't supported. The third row is the same: other people have tested this protocol on an AK820 MAX and an AK820 Pro, but not our version of it, and the other models are only known from AJAZZ's web driver. If yours isn't recognised, press Connect in the web app or run `openajazz devices`: both show the details we need to add it.

Have another AJAZZ board? Plug it in, run `openajazz devices` on Linux (it lists unsupported keyboards too), and open an issue with that board's lines and the name of the vendor driver package.

## Get it

Pick one:

| | |
|---|---|
| **Web, no install** | open **[openajazz.vercel.app](https://openajazz.vercel.app)** in Chrome, Edge or Opera on a computer |
| **Desktop app (Flatpak)** | download `openajazz-<version>.flatpak` from [releases](https://github.com/shrey715/openajazz/releases/latest), then `flatpak install --user openajazz-*.flatpak` |
| **pipx / uv** | `pipx install 'openajazz[music]'` or `uv tool install 'openajazz[music]'` |
| **AppImage** | grab it from [releases](https://github.com/shrey715/openajazz/releases/latest), `chmod +x`, run |

### Linux permissions

Once, so you don't need sudo (the web app needs this too):

```sh
openajazz udev --install      # then replug the keyboard or dongle
```

It only opens the keyboard's settings interface to your user, never the typing one.

## Use it

```sh
openajazz                          # full-screen TUI
openajazz gui                      # desktop app (or launch "openajazz" from your app menu with the Flatpak)
openajazz status                   # battery
openajazz light breathing -c cyan  # effect + colour (openajazz modes lists them)
openajazz lights off               # and `on` brings your lighting back
openajazz custom -a 101010 w=red a=red s=red d=red
openajazz remap capslock esc
openajazz macro f12 +lctrl c -lctrl
openajazz music --background       # lights follow what's playing, terminal can close
openajazz autostart music          # ...and start that at every login
openajazz --help                   # everything else
```

Coming from ak820ctl? Same commands under the new name; your saved settings and presets move over on first run.

## What doesn't work (yet)

- Bluetooth: plug in the cable or dongle to change settings.
- Phones: browsers on phones don't support WebHID.
- Firmware updates and mouse-button assignments aren't supported.

More detail: [CHANGELOG](https://github.com/shrey715/openajazz/blob/main/CHANGELOG.md) · [PROTOCOL.md](https://github.com/shrey715/openajazz/blob/main/PROTOCOL.md) · [issues](https://github.com/shrey715/openajazz/issues)

## Credits

Hardware test results, the colour palette, live-frame behaviour and the effect previews come from [prasoondev/ajazz-linux](https://github.com/prasoondev/ajazz-linux) (MIT).

AK820 Pro family support is built on the protocol work, effect lists and key tables of these projects, all MIT:

- [igordev96/AJAZZ-AK820-Pro-Driver](https://github.com/igordev96/AJAZZ-AK820-Pro-Driver), a full browser driver for the AK820 Pro, with remaps and the screen
- [deddroid/ak820-rs](https://github.com/deddroid/ak820-rs), a Linux and Windows app and CLI
- [hcristosm/ak820-linux](https://github.com/hcristosm/ak820-linux), a Linux app and CLI

Lighting for AJAZZ's web-driver keyboards is our own implementation. The protocol was read from AJAZZ's web driver for interoperability and checked against hcristosm's project and [chudoyoodo/ajazz-ak820-max-he](https://github.com/chudoyoodo/ajazz-ak820-max-he) (MIT), a full app for the magnetic AK820 MAX with rapid trigger and remaps. No AJAZZ code or artwork is included.

If you have an AK820 Pro, try them too: they do more on that keyboard than openajazz does. Their licence notices are in [THIRD_PARTY_NOTICES.txt](https://github.com/shrey715/openajazz/blob/main/THIRD_PARTY_NOTICES.txt).

MIT licensed. "AJAZZ" and "AK820" are trademarks of their owner, used here only to say what hardware this is for.
