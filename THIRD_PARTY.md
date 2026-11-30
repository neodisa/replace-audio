# Third-party components

Replace Audio is distributed under GPL-3.0-or-later. Its native tools are separate
executables, built from the unmodified sources pinned in `packaging/sources.json`.
Every release includes their source archives and the build script in
`Replace-Audio-<version>-native-sources.zip` alongside the application archives.

- FFmpeg 8.1.4 — LGPL-2.1-or-later, https://ffmpeg.org/ . Built without optional
  external codecs, network support, GPL or nonfree options. Video is copied;
  FFmpeg's built-in audio codecs and filters perform extraction and muxing.
- Rubber Band 4.0.0 — GPL-2.0-or-later, https://breakfastquay.com/rubberband/ .
  Built-in FFT and resampler; no external FFT or resampler libraries.
- libsndfile 1.2.2 — LGPL-2.1-or-later, https://github.com/libsndfile/libsndfile .
  The native Rubber Band utility links a static WAV-capable build. Its exact source
  and rebuild instructions are supplied so this component can be modified/relinked.
- Python and Tcl/Tk — PSF and Tcl/Tk licenses, https://www.python.org/ and
  https://www.tcl.tk/ . Included by PyInstaller; no separate installation required.
- NumPy and SciPy — BSD licenses, https://numpy.org/ and https://scipy.org/ .
  Their wheels include numerical runtime libraries and corresponding notices.
- SoundFile — BSD-3-Clause, https://github.com/bastibe/python-soundfile . Its wheel
  includes libsndfile and license notices.
- CFFI and pycparser — MIT/BSD, https://cffi.readthedocs.io/ .
- PyInstaller — GPL with a bootloader exception permitting distribution of the
  bundled application, https://pyinstaller.org/ .

Native license texts and Python distribution notices are included in the bundle's
`licenses` directory. Python package versions are recorded in requirements files.
The application source at each release tag, together with the native source archive,
provides the application build inputs. Building also needs the platform compiler
and build tools listed in `.github/workflows/release.yml`.
