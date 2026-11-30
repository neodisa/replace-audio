#!/usr/bin/env bash
# Invoke from repository root after fetch_sources.py. Requires C/C++, make,
# cmake, meson, ninja and pkg-config. Windows: MSYS2 UCRT64 toolchain.
set -eo pipefail
repo_root="$(pwd)"
source_cache="$repo_root/packaging/cache"
output_dir="$repo_root/packaging/native"
work_dir="$(mktemp -d "${TMPDIR:-/tmp}/replace-audio-native.XXXXXX")"
trap 'rm -rf "$work_dir"' EXIT
prefix="$work_dir/prefix"
mkdir -p "$prefix" "$output_dir/bin" "$output_dir/licenses"
cd "$work_dir"
tar -xf "$source_cache/ffmpeg-8.1.4.tar.xz"
tar -xf "$source_cache/libsndfile-1.2.2.tar.xz"
tar -xf "$source_cache/rubberband-4.0.0.tar.bz2"
workers="${BUILD_JOBS:-4}"
exe_suffix=""
ffmpeg_platform=()
meson_platform=()
case "$(uname -s)" in
  Darwin)
    export MACOSX_DEPLOYMENT_TARGET="${MACOSX_DEPLOYMENT_TARGET:-14.0}"
    ;;
  MINGW*|MSYS*|UCRT*)
    exe_suffix=".exe"
    ffmpeg_platform=(--target-os=mingw32 --extra-ldflags=-static)
    meson_platform=(-Dcpp_link_args=-static -Dc_link_args=-static)
    ;;
esac
cmake -S libsndfile-1.2.2 -B sndfile-build -G Ninja \
  -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$prefix" \
  -DCMAKE_INSTALL_LIBDIR=lib -DBUILD_SHARED_LIBS=OFF -DBUILD_TESTING=OFF \
  -DBUILD_PROGRAMS=OFF -DBUILD_EXAMPLES=OFF -DENABLE_EXTERNAL_LIBS=OFF \
  -DENABLE_MPEG=OFF -DENABLE_CPACK=OFF
cmake --build sndfile-build --parallel "$workers"
cmake --install sndfile-build
export PKG_CONFIG_PATH="$prefix/lib/pkgconfig"
meson setup rb-build rubberband-4.0.0 --prefix="$prefix" \
  --buildtype=release --default-library=static -Dprefer_static=true \
  -Dfft=builtin -Dresampler=builtin -Dcmdline=enabled -Dcpp_args="-include stddef.h" \
  -Djni=disabled -Dladspa=disabled -Dlv2=disabled -Dvamp=disabled -Dtests=disabled \
  "${meson_platform[@]}"
meson compile -C rb-build -j "$workers"
cp "rb-build/rubberband$exe_suffix" "$output_dir/bin/"
cd ffmpeg-8.1.4
./configure --prefix="$prefix" --disable-autodetect --disable-network \
  --disable-doc --disable-debug --disable-ffplay --disable-shared --enable-static \
  --disable-x86asm "${ffmpeg_platform[@]}"
make -j "$workers"
cp "ffmpeg$exe_suffix" "ffprobe$exe_suffix" "$output_dir/bin/"
cp COPYING.LGPLv2.1 "$output_dir/licenses/FFmpeg-LGPL-2.1.txt"
cp ../rubberband-4.0.0/COPYING "$output_dir/licenses/RubberBand-GPL.txt"
cp ../libsndfile-1.2.2/COPYING "$output_dir/licenses/libsndfile-LGPL.txt"
cp ffbuild/config.log "$output_dir/ffmpeg-config.log"
printf '%s\n' "Native tools ready in $output_dir"
