# AMD XTTS v2 Server — Windows setup

This project runs Coqui XTTS v2 behind an `aiohttp` web server and uses an AMD GPU through the Windows ROCm/PyTorch packages.

<img width="1623" height="963" alt="Screenshot 2026-12-23 at 23-54-07 AMD TTS Studio" src="https://github.com/user-attachments/assets/7e42cbb2-a8a7-4da7-95aa-d7cc4b93504d" />


## 1. Tested package layout

The dependency files in this folder are split deliberately:

- `requirements.txt` contains the pinned Python packages from the supplied environment, except for the AMD ROCm SDK and AMD PyTorch packages.
- ROCm SDK, `torch`, `torchvision` and `torchaudio` must be installed separately from AMD's repository. Do **not** install generic CPU versions of these packages from PyPI.

The instructions below use the AMD ROCm 7.2.1 Windows package set:

| Component | Version |
|---|---|
| Python | 3.12, 64-bit |
| PyTorch | 2.9.1 + ROCm 7.2.1 |
| TorchAudio | 2.9.1 + ROCm 7.2.1 |
| TorchVision | 0.24.1 + ROCm 7.2.1 |
| ROCm SDK packages | 7.2.1 |

AMD's ROCm 7.2.1 PyTorch instructions specify Python 3.12 and AMD Software driver 26.2.2. Check the current [AMD installation guide](https://rocm.docs.amd.com/projects/radeon-ryzen/en/docs-7.2.1/docs/install/installrad/windows/install-pytorch.html) and [Windows GPU compatibility matrix](https://rocm.docs.amd.com/projects/radeon-ryzen/en/latest/docs/compatibility/compatibilityrad/windows/windows_compatibility.html) before installing. Supported GPU models depend on the exact ROCm release.

## 2. Install the AMD graphics driver

1. Install the AMD Software: Adrenalin Edition driver required by the ROCm 7.2.1 guide (the guide lists version 26.2.2).
2. Restart Windows after the driver installation.
3. Make sure the target GPU is listed in AMD's Windows compatibility matrix.

The AMD display driver is a system-level component. Installing Python packages or packaging the application as an EXE does not replace it.

## 3. Install Python 3.12 and create a virtual environment

Install 64-bit Python 3.12 for Windows. Then open PowerShell in the project directory and run:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip setuptools wheel
```

If PowerShell blocks activation, use Command Prompt instead:

```bat
py -3.12 -m venv .venv
.venv\Scripts\activate.bat
python -m pip install --upgrade pip setuptools wheel
```

Confirm that the virtual environment is active and uses Python 3.12:

```bat
python --version
python -c "import sys; print(sys.executable)"
```

## 4. Install the AMD ROCm 7.2.1 SDK packages

Run this inside the activated virtual environment:

```powershell
python -m pip install --no-cache-dir `
  "https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1/rocm_sdk_core-7.2.1-py3-none-win_amd64.whl" `
  "https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1/rocm_sdk_devel-7.2.1-py3-none-win_amd64.whl" `
  "https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1/rocm_sdk_libraries_custom-7.2.1-py3-none-win_amd64.whl" `
  "https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1/rocm-7.2.1.tar.gz"
```

Use the versions and URLs from one ROCm release consistently. Do not mix the older `rocmsdk20260116`/7.2.0 development wheels with the 7.2.1 wheels below.

## 5. Install AMD PyTorch and TorchVision

Install the AMD builds, not the standard PyPI builds:

```powershell
python -m pip install --no-cache-dir `
  "https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1/torch-2.9.1%2Brocm7.2.1-cp312-cp312-win_amd64.whl" `
  "https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1/torchvision-0.24.1%2Brocm7.2.1-cp312-cp312-win_amd64.whl"
```

## 6. TorchAudio installation note / workaround

The older AMD package list may contain a `torchaudio` link from the 7.2.0 package set (`2.9.1+rocmsdk20260116`) while the rest of the environment is being moved to another package set. Mixing those builds is not recommended.

For the ROCm 7.2.1 environment above, install the matching AMD TorchAudio wheel explicitly **after** installing the matching PyTorch build:

```powershell
python -m pip uninstall -y torchaudio
python -m pip install --no-cache-dir --no-deps `
  "https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1/torchaudio-2.9.1%2Brocm7.2.1-cp312-cp312-win_amd64.whl"
```

Why this order:

- The TorchAudio wheel must match the installed PyTorch release and ROCm build.
- `--no-deps` prevents pip from trying to replace the AMD PyTorch package with a different build while installing TorchAudio.
- Do not install `torchaudio` from the regular PyPI index as a fallback for this ROCm environment.

If you specifically need to stay on the older AMD 7.2.0 development stack, use the matching `torch`, `torchaudio` and `torchvision` wheels from that same release instead of mixing them with 7.2.1.

## 7. Install the project Python dependencies

With the ROCm packages already installed:

```powershell
python -m pip install -r requirements.txt
```

`requirements.txt` intentionally does not list:

- `rocm`
- `rocm-sdk-core`
- `rocm-sdk-devel`
- `rocm-sdk-libraries-custom`
- `torch`
- `torchaudio`
- `torchvision`

Those are installed in the AMD-specific steps above.

## 8. Verify the environment

Run:

```powershell
python -m pip check
```

Then verify the PyTorch GPU runtime and TorchAudio import:

```powershell
python -c "import torch, torchaudio, soundfile; print('torch:', torch.__version__); print('torchaudio:', torchaudio.__version__); print('HIP:', torch.version.hip); print('GPU available:', torch.cuda.is_available()); print('GPU:', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'not detected')"
```

On a correctly configured supported system, `torch.cuda.is_available()` should print `True`. ROCm exposes its device through PyTorch's `torch.cuda` interface on this Windows package build.

## 9. Run the server

Place `voice.wav` next to the Python server file, activate `.venv`, and run:

```powershell
python amd_tts_server.py
```

The web interface is expected at:

```text
http://127.0.0.1:5010
```

For access from another device on the same trusted LAN, use the server PC's LAN IP, for example `http://192.168.1.100:5010`, and allow inbound TCP port `5010` in Windows Firewall. The server binds to `0.0.0.0`; it has no authentication, so do not expose it directly to the public internet.

The first run may download XTTS model files. Keep the `models` directory beside the server so the configured portable model cache can be used.

## 10. Build with PyInstaller

The pinned PyInstaller packages are included in `requirements.txt`. If the project uses the supplied spec file:

```powershell
pyinstaller AmdTtsServer.spec
```

Copy the complete generated application directory, not just the EXE. Include `voice.wav` and any required model data next to the executable as expected by the server.

An EXE bundles Python application files and selected Python libraries; it does not install the AMD graphics driver on another PC. Every target computer that runs GPU inference must have a supported AMD GPU, the required Windows driver, and a compatible ROCm/PyTorch runtime.

## References

- [AMD ROCm 7.2.1 — PyTorch installation on Windows](https://rocm.docs.amd.com/projects/radeon-ryzen/en/docs-7.2.1/docs/install/installrad/windows/install-pytorch.html)
- [AMD ROCm — Windows GPU compatibility matrix](https://rocm.docs.amd.com/projects/radeon-ryzen/en/latest/docs/compatibility/compatibilityrad/windows/windows_compatibility.html)
- [AMD ROCm 7.2.1 Windows package repository](https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1/)
