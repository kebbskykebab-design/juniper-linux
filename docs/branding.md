<!-- SPDX-License-Identifier: CC-BY-4.0 -->

Copyright 2026 kebbskykebab-design. Original Juniper documentation is licensed under [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/). Third-party software, code, assets, names and notices retain their applicable terms.

# System identity and branding

Juniper targets x86_64 glibc and UEFI. The project is developing a minimal command-line profile and an Xfce profile. Both profiles share the same system identity and package-management foundation.

Contributors should keep user-visible identity consistent with the system identity metadata, startup messages, installer and desktop integration. Avoid duplicating identity data or overwriting user configuration. Preserve upstream attribution and compatibility metadata wherever applicable. Juniper branding does not imply ownership of upstream projects or assets.

The names, logos and artwork are separate from this documentation license. Review and retain their applicable permissions before using or distributing them. These design notes describe development intent, not the contents or acceptance status of a released image.

## Terminal artwork

Use `juniper-fetch` for compact art or `fastfetch` for the system default.
The canonical grid is `/usr/share/juniper/logo.txt`. A # marks green wood or
foliage and an o marks a blue cone. Spaces are transparent. Both characters
occupy one column. Packaging samples pairs for the compact grid, giving
berries priority. The installer and login message use plain text. The Xfce
icon uses the same cells. No special font or runtime conversion is required.

For a new reader, try `juniper-fetch logo plain` or `juniper-fetch logo small`.
These print uncolored artwork even in a terminal. The v1 registry in
`/usr/share/juniper/logo-v1.tsv` maps a name and a tab to one fixed format
(full, compact, fastfetch, fastfetch-small or neo). Add a unique lowercase
name in the package source and exercise it with `python3 tests/branding-source.py`.
For example, a row mapping future to compact lets a future tool request
`juniper-fetch logo future`. The registry only exports data. It cannot
launch an executable, expand a path or change another program's defaults.
For an unsupported renderer, request a native Juniper ID and logo upstream
with the grid, attribution and width tests before adding another wrapper.

Fastfetch files use $1 and $2, and Neo files use `${c1}` and `${c2}`.
Set palette slots to green and bright blue. The helper also selects 256-color
and RGB palettes for Fastfetch based on TERM and COLORTERM. Actual contrast
depends on the terminal palette. The helper requests plain output on pipes,
dumb terminals and NO_COLOR. Native commands and explicit options use the
reader's own rules. A saved Fastfetch or Neo configuration takes precedence
over helper art. Use native commands for fully customized output.

### Reader survey

Void availability below refers to [this recipe snapshot](https://github.com/void-linux/void-packages/tree/1183ba140660ff38f736eddb31bc530c684f30fd/srcpkgs),
not every mirror or later release. Optional means absent under that name.
Versions or source revisions identify the reviewed interfaces. No optional
reader is installed by the artwork package.

| Reader and upstream | Source and license | Role and integration |
|---|---|---|
| [Fastfetch](https://github.com/fastfetch-cli/fastfetch/blob/2.71.0/doc/json_schema.json) | Void 2.56.0_1, Juniper binary 2.71.0_1, MIT | System. Native file palette and XDG config. Use --logo none to hide it. |
| [Pfetch](https://github.com/dylanaraps/pfetch/blob/0.6.0/pfetch) | Void 0.6.0_2, MIT | System. No PF_CUSTOM_ASCII. Needs a native case or patch. Leave /usr/bin/pfetch alone. |
| [Juniper Pfetch](https://github.com/Un1q32/pfetch/blob/edb1a9aed4ca3eda5364f29a21ab231507b40346/pfetch) | Separate package 1.11.0, MIT upstream | System. Use juniper-pfetch or juniper-fetch pfetch. The reader measures only basic SGR 3x colors correctly and renders in bold. PF_CUSTOM_ASCII selects personal art. |
| [ufetch](https://gitlab.com/jschx/ufetch/-/blob/v0.4/ufetch-void) | Void 0.4_1, MIT | System. Void installs ufetch-void with fixed name and art. Needs a separate Juniper script. |
| [cpufetch](https://github.com/Dr-Noob/cpufetch) | Void 1.06_1, GPL-2.0-or-later | Keep CPU vendor art. |
| [onefetch](https://onefetch.dev) | Void 2.25.0_1, MIT | Keep repository language art. |
| [inxi](https://smxi.org/docs/inxi.htm) | Void 3.3.39.1_1, GPL-3.0-or-later | Diagnostic text. No logo needed. |
| [Neofetch](https://github.com/dylanaraps/neofetch/wiki/Custom-Ascii-art-file-format) | Optional 7.1.0, MIT | System. juniper-fetch neofetch uses a token file and explicit palette. |
| [Hyfetch and Neowofetch](https://github.com/hykilpikonna/hyfetch/tree/2.1.1) | Optional 2.1.1 distribution, MIT | System. juniper-fetch neowofetch uses Neo tokens. juniper-fetch hyfetch passes plain art for recoloring by the selected pride scheme. |
| [Screenfetch](https://github.com/KittyKatt/screenFetch/tree/v3.9.1) | Optional 3.9.1, GPL-3.0-or-later | System. juniper-fetch screenfetch prints the grid above native -n output via -a. This avoids the [random shuffle](https://github.com/KittyKatt/screenFetch/blob/v3.9.1/screenfetch-dev#L6033-L6049). Options or ~/.screenfetchOR select native behavior. |
| [Macchina](https://github.com/Macchina-CLI/macchina/tree/d3a1b61) | Optional 6.4.0, MIT | System. In a theme set custom_ascii.path to /usr/share/juniper/logo.txt and use a single theme color. |
| [Archey4](https://github.com/HorlogeSkynet/archey4/tree/660868b) | Optional 4.15.0.0, GPLv3 | System. Needs a distribution entry and logo module. |
| [afetch](https://github.com/13-CF/afetch/tree/db468f1) | Optional db468f1, GPLv3 | System. Compiled C distribution branches need a patch. |
| [nitch](https://github.com/ssleert/nitch/tree/142fd89) | Optional 0.2.2, MIT | System. Customize the Nim logo module and rebuild. |
| [NerdFetch](https://github.com/ThatOneCalculator/NerdFetch/tree/v8.5.5) | Optional 8.5.5, MIT | System. Font glyph mappings need a script change. |
| [fetch](https://github.com/areofyl/fetch/tree/02d52a2) | Optional 02d52a2, ISC | System. Use a copy of the plain grid in ~/.config/fetch/logo.txt if absent. Its Fastfetch name lookup requires upstream registration. |
| [rxfetch](https://github.com/Mangeshrex/rxfetch/tree/5eb3582) | Optional 5eb3582, GPLv3 | System. Fixed script layout and icons require editing the script. |

Fetchmail and libfetch handle mail and transfers. They have no distribution
artwork. This survey cannot guarantee coverage of future programs or forks.

## Xfce photographs

Only the Xfce package carries the five original JPEGs (22,287,082 bytes
combined). Keep the original compression without recompression or cropping.
The package ARTWORK-NOTICE pins dimensions, SHA256, authors and download URLs.
The new-session default is the 1448 × 1086 juniper fruit photo, scaled to fit.
Widescreen monitors can show side margins and scaling cannot add detail.
The four larger alternatives exceed 3840 × 2160. Ridgeline remains the
greeter background and missing-file fallback. Existing desktop settings win.
