# FFmpeg LGPL-2.1-or-later Source-Build Candidate

This directory holds an **opt-in, pinned-source build recipe** for FFmpeg (`7.1.6`, build ID `ffmpeg-7.1.6-vxbuild.1`). It lives outside `mirrors/*/sync.yml` so existing GitHub Releases, nightly mirroring rules, and default `vx` provider sources remain unchanged.

## Why This Exists

- `mirrors/ffmpeg/sync.yml` archives third-party prebuilt binaries from `BtbN/FFmpeg-Builds` (`latest`), which is a **mirroring rule**, not a self-build from source.
- Those BtbN LGPL builds are configured with `--enable-version3` and ship an **LGPL-3.0** `LICENSE.txt`; `mirrors/ffmpeg/sync.yml` has been updated to reflect `LGPL-3.0-or-later`.
- Rolling `latest` releases rotate out older lines (for example, `7.1` is no longer present in BtbN `latest`).
- This recipe builds directly from the pinned official `ffmpeg-7.1.6.tar.xz` source tarball with `--disable-gpl --disable-nonfree --disable-version3 --disable-autodetect` and zero external libraries, producing standalone Windows x64 `ffmpeg.exe` and `ffprobe.exe` binaries under **LGPL-2.1-or-later**.

Upstream source terms stay separate from repository tooling metadata. Do not apply a repository tooling license to FFmpeg binaries.

## Opt-In VX Consumption

VX's explicit custom-source configuration (`[providers.ffmpeg]`) lets consumers select an independently built schema-v1 Rez bundle repository without modifying built-in providers:

```toml
[providers.ffmpeg]
source = "file:///path/to/ffmpeg-source-build-repo"

[providers.ffmpeg.release_tags]
"7.1.6" = "ffmpeg-7.1.6-vxbuild.1"

[tools]
ffmpeg = "7.1.6"
```

Removing `source` (or setting `source = ""` in project `vx.toml`) restores the default provider source without removing isolated installs.

## Notes on Reproducible Flags

- Because `--disable-zlib` and `--disable-autodetect` keep external libraries empty, `png` decoding is automatically disabled at configure time, and `lavfi` synthetic generators require `wrapped_avframe` decoding if used directly. Offline media smoke tests pipe `rawvideo` frames through `stdin` to encode and probe MP4 output with zero external dependencies.
- `build-windows-x64.sh` is an opt-in recipe validated in an isolated Windows x64 MSYS2/MinGW-w64 environment; it does not publish or overwrite any GitHub Releases.
