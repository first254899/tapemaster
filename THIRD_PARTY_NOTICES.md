# Third-party notices

The Windows build collects license files from the installed dependency distributions in
`licenses/`, together with the Python runtime license.

- Qt and Qt for Python are used under the applicable LGPLv3 terms. Qt modules and plugins
  are separate shared libraries under `_internal/PySide6`. Recipients may replace those
  libraries with compatible builds and debug their modifications. Corresponding sources
  for the Qt and PySide release used by a build are available from the
  [Qt source archive](https://download.qt.io/archive/qt/) and
  [Qt for Python source archive](https://download.qt.io/official_releases/QtForPython/).
  See [Qt for Python licensing](https://doc.qt.io/qtforpython-6/licenses.html).
- [ONNX Runtime](https://github.com/microsoft/onnxruntime) is used under the MIT license.
- [NumPy](https://numpy.org/) is used under the BSD 3-Clause license. Its Windows wheel
  carries additional notices, including notices for the math and compiler runtimes.
- [SentencePiece](https://github.com/google/sentencepiece) and
  [Hugging Face Hub](https://github.com/huggingface/huggingface_hub) are used under Apache 2.0.
- [SoundFile](https://github.com/bastibe/python-soundfile) is used under BSD 3-Clause. The
  Windows wheel ships [libsndfile](https://libsndfile.github.io/libsndfile/) under its
  applicable LGPL terms. Compatible shared libraries can be replaced under
  `_internal/_soundfile_data`.
- [PyInstaller](https://pyinstaller.org/) provides the bootloader under its GPL exception.
- [OpenThai 2.1 ASR Edge](https://huggingface.co/iapp/OpenThai2.1-ASR-Edge-20261205)
  is developed by iApp Technology under the
  [OpenThai Community License 1.0](https://huggingface.co/iapp/OpenThai2.1-ASR-Edge-20261205/blob/main/LICENSE).
  The app fetches official assets directly when requested and keeps them outside the distribution.
- FFmpeg is provided by a guided installation from the external build distributor.
  The portable ZIP contains no FFmpeg binaries.
