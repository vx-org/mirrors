#!/usr/bin/env bash
# Reproducible Windows x64 LGPL-2.1-or-later source build for FFmpeg 7.1.6.
# Run inside MSYS2 MINGW64 (e.g., PATH="/mingw64/bin:/usr/bin:/bin").
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK_DIR="${1:-./ffmpeg-source-build-work}"
JOBS="${JOBS:-$(nproc 2>/dev/null || echo 4)}"

TOOL="ffmpeg"
VERSION="7.1.6"
BUILD_ID="ffmpeg-7.1.6-vxbuild.1"
SOURCE_URL="https://ffmpeg.org/releases/ffmpeg-7.1.6.tar.xz"
SOURCE_SHA256="d1406dea139dba8b99409d78222272fe25fe30cc5dad7e11c70874f45e4ed17f"

mkdir -p "$WORK_DIR/src" "$WORK_DIR/build" "$WORK_DIR/dist" "$WORK_DIR/out"
WORK_DIR="$(cd "$WORK_DIR" && pwd)"
TARBALL="$WORK_DIR/src/ffmpeg-${VERSION}.tar.xz"

if [[ ! -f "$TARBALL" ]]; then
  curl -fsSL --max-time 120 -o "$TARBALL" "$SOURCE_URL"
fi

ACTUAL_SHA="$(sha256sum "$TARBALL" | awk '{print $1}')"
if [[ "$ACTUAL_SHA" != "$SOURCE_SHA256" ]]; then
  echo "ERROR: source SHA-256 mismatch: expected $SOURCE_SHA256, got $ACTUAL_SHA" >&2
  exit 1
fi

if [[ ! -d "$WORK_DIR/src/ffmpeg-${VERSION}" ]]; then
  tar -xJf "$TARBALL" -C "$WORK_DIR/src"
fi

(
  cd "$WORK_DIR/build"
  "$WORK_DIR/src/ffmpeg-${VERSION}/configure" \
    --prefix="$(cd "$WORK_DIR/dist" && pwd)" \
    --arch=x86_64 \
    --target-os=mingw32 \
    --enable-static \
    --disable-shared \
    --disable-gpl \
    --disable-nonfree \
    --disable-version3 \
    --disable-autodetect \
    --disable-x86asm \
    --disable-doc \
    --disable-debug \
    --disable-ffplay \
    --extra-version=vxbuild.1 \
    --extra-ldflags="-static -static-libgcc" \
    --disable-everything \
    --enable-ffmpeg \
    --enable-ffprobe \
    --enable-protocol=file,pipe \
    --enable-demuxer=rawvideo,pcm_s16le,wav,mov,matroska,image2,lavfi \
    --enable-muxer=rawvideo,pcm_s16le,wav,mp4,matroska,image2,null,hash,framemd5 \
    --enable-decoder=rawvideo,pcm_s16le,mpeg4,h264,aac,png,mjpeg \
    --enable-encoder=rawvideo,pcm_s16le,mpeg4,aac,mjpeg \
    --enable-parser=h264,mpeg4video,aac,mpegaudio \
    --enable-filter=testsrc,testsrc2,sine,color,null,scale,format,aresample,anull \
    --enable-indev=lavfi \
    --enable-swscale \
    --enable-swresample \
    --enable-avfilter \
    --enable-avformat \
    --enable-avcodec \
    --enable-avutil \
    --enable-avdevice \
    --enable-network \
    --disable-iconv \
    --disable-bzlib \
    --disable-lzma \
    --disable-zlib \
    --disable-schannel

  make -j"$JOBS"
  make install
)

echo "Built ${BUILD_ID} under $WORK_DIR/dist/bin"
"$WORK_DIR/dist/bin/ffmpeg.exe" -version | head -n 3
"$WORK_DIR/dist/bin/ffprobe.exe" -version | head -n 2
echo "Recipe: $SCRIPT_DIR/recipe.json"
