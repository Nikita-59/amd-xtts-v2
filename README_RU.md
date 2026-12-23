# AMD XTTS v2 Server — установка в Windows

Проект запускает Coqui XTTS v2 через веб-сервер `aiohttp` и использует видеокарту AMD через Windows-пакеты ROCm/PyTorch.

<img width="1623" height="963" alt="Screenshot 2026-12-23 at 23-54-07 AMD TTS Studio" src="https://github.com/user-attachments/assets/6935455f-2499-4461-9193-d97bbb16b3f1" />

## 1. Как разделены зависимости

Файлы зависимостей намеренно разделены:

- `requirements.txt` содержит зафиксированные Python-пакеты из предоставленного списка, кроме AMD ROCm SDK и AMD-сборок PyTorch.
- ROCm SDK, `torch`, `torchvision` и `torchaudio` устанавливаются отдельно из репозитория AMD. **Не устанавливайте вместо них обычные CPU-версии из PyPI.**

Ниже приведена согласованная связка AMD ROCm 7.2.1:

| Компонент | Версия |
|---|---|
| Python | 3.12, 64-bit |
| PyTorch | 2.9.1 + ROCm 7.2.1 |
| TorchAudio | 2.9.1 + ROCm 7.2.1 |
| TorchVision | 0.24.1 + ROCm 7.2.1 |
| Пакеты ROCm SDK | 7.2.1 |

В инструкции AMD для ROCm 7.2.1 указаны Python 3.12 и драйвер AMD Software версии 26.2.2. Перед установкой проверьте [официальную инструкцию AMD](https://rocm.docs.amd.com/projects/radeon-ryzen/en/docs-7.2.1/docs/install/installrad/windows/install-pytorch.html) и [таблицу совместимости видеокарт для Windows](https://rocm.docs.amd.com/projects/radeon-ryzen/en/latest/docs/compatibility/compatibilityrad/windows/windows_compatibility.html). Поддерживаемые видеокарты зависят от конкретного выпуска ROCm.

## 2. Установка драйвера AMD

1. Установите AMD Software: Adrenalin Edition с версией драйвера, требуемой инструкцией ROCm 7.2.1 (в документации указана версия 26.2.2).
2. Перезагрузите Windows.
3. Убедитесь, что ваша видеокарта присутствует в таблице совместимости AMD для Windows.

Драйвер AMD — системный компонент. Установка Python-пакетов или упаковка программы в EXE не заменяет его.

## 3. Установка Python 3.12 и создание виртуальной среды

Установите 64-разрядный Python 3.12 для Windows. Затем откройте PowerShell в папке проекта и выполните:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip setuptools wheel
```

Если PowerShell запрещает активацию, используйте CMD:

```bat
py -3.12 -m venv .venv
.venv\Scripts\activate.bat
python -m pip install --upgrade pip setuptools wheel
```

Проверьте, что активирована именно виртуальная среда и используется Python 3.12:

```bat
python --version
python -c "import sys; print(sys.executable)"
```

## 4. Установка AMD ROCm 7.2.1 SDK

Выполните команду внутри активированной виртуальной среды:

```powershell
python -m pip install --no-cache-dir `
  "https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1/rocm_sdk_core-7.2.1-py3-none-win_amd64.whl" `
  "https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1/rocm_sdk_devel-7.2.1-py3-none-win_amd64.whl" `
  "https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1/rocm_sdk_libraries_custom-7.2.1-py3-none-win_amd64.whl" `
  "https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1/rocm-7.2.1.tar.gz"
```

Используйте версии и ссылки из одного выпуска ROCm. Не смешивайте более старые dev-сборки `rocmsdk20260116`/ROCm 7.2.0 с приведёнными ниже пакетами 7.2.1.

## 5. Установка AMD PyTorch и TorchVision

Установите AMD-сборки, а не стандартные пакеты PyPI:

```powershell
python -m pip install --no-cache-dir `
  "https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1/torch-2.9.1%2Brocm7.2.1-cp312-cp312-win_amd64.whl" `
  "https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1/torchvision-0.24.1%2Brocm7.2.1-cp312-cp312-win_amd64.whl"
```

## 6. Примечание об установке TorchAudio и исправленный способ

В старом списке AMD может находиться ссылка на `torchaudio` из набора ROCm 7.2.0 (`2.9.1+rocmsdk20260116`), в то время как остальное окружение уже переводится на другой набор. Смешивать эти сборки не рекомендуется.

Для описанного выше окружения ROCm 7.2.1 установите подходящий AMD wheel TorchAudio отдельно, **после** установки соответствующей сборки PyTorch:

```powershell
python -m pip uninstall -y torchaudio
python -m pip install --no-cache-dir --no-deps `
  "https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1/torchaudio-2.9.1%2Brocm7.2.1-cp312-cp312-win_amd64.whl"
```

Зачем нужен такой порядок:

- Wheel TorchAudio должен соответствовать версии PyTorch и сборке ROCm.
- Параметр `--no-deps` не позволяет pip пытаться заменить AMD-сборку PyTorch другой сборкой во время установки TorchAudio.
- Не устанавливайте обычный `torchaudio` из PyPI в качестве замены для этого ROCm-окружения.

Если необходимо остаться именно на старом dev-наборе AMD 7.2.0, используйте согласованные `torch`, `torchaudio` и `torchvision` из одного и того же выпуска, не смешивая их с 7.2.1.

## 7. Установка зависимостей проекта

Когда ROCm-пакеты уже установлены, выполните:

```powershell
python -m pip install -r requirements.txt
```

В `requirements.txt` намеренно отсутствуют:

- `rocm`
- `rocm-sdk-core`
- `rocm-sdk-devel`
- `rocm-sdk-libraries-custom`
- `torch`
- `torchaudio`
- `torchvision`

Они устанавливаются отдельно на предыдущих шагах по инструкции AMD.

## 8. Проверка окружения

Выполните:

```powershell
python -m pip check
```

Затем проверьте PyTorch, обнаружение GPU и импорт TorchAudio:

```powershell
python -c "import torch, torchaudio, soundfile; print('torch:', torch.__version__); print('torchaudio:', torchaudio.__version__); print('HIP:', torch.version.hip); print('GPU available:', torch.cuda.is_available()); print('GPU:', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'not detected')"
```

На корректно настроенной поддерживаемой системе `torch.cuda.is_available()` должен вывести `True`. В этой Windows-сборке ROCm PyTorch предоставляет доступ к устройству через интерфейс `torch.cuda`.

## 9. Запуск сервера

Положите `voice.wav` рядом с Python-файлом сервера, активируйте `.venv` и выполните:

```powershell
python amd_tts_server.py
```

Веб-интерфейс должен открываться по адресу:

```text
http://127.0.0.1:5010
```

Для доступа с другого устройства в доверенной локальной сети используйте LAN-IP компьютера с сервером, например `http://192.168.1.100:5010`, и разрешите входящие TCP-подключения к порту `5010` в брандмауэре Windows. Сервер слушает `0.0.0.0` и не имеет авторизации, поэтому не открывайте его напрямую в публичный интернет.

При первом запуске могут скачиваться файлы модели XTTS. Оставьте папку `models` рядом с сервером, чтобы использовался настроенный переносимый кеш моделей.

## 10. Сборка через PyInstaller

Закреплённые версии PyInstaller уже включены в `requirements.txt`. Если используется предоставленный spec-файл, выполните:

```powershell
pyinstaller AmdTtsServer.spec
```

Переносите всю созданную папку приложения, а не только EXE. Положите `voice.wav` и необходимые файлы модели рядом с исполняемым файлом в соответствии с настройками сервера.

EXE включает Python-код и выбранные Python-библиотеки, но не устанавливает драйвер AMD на другой компьютер. На каждом компьютере, где выполняется GPU-синтез, должны быть поддерживаемая видеокарта AMD, необходимый драйвер Windows и совместимое ROCm/PyTorch-окружение.

## Ссылки

- [AMD ROCm 7.2.1 — установка PyTorch в Windows](https://rocm.docs.amd.com/projects/radeon-ryzen/en/docs-7.2.1/docs/install/installrad/windows/install-pytorch.html)
- [AMD ROCm — таблица совместимости видеокарт Windows](https://rocm.docs.amd.com/projects/radeon-ryzen/en/latest/docs/compatibility/compatibilityrad/windows/windows_compatibility.html)
- [Репозиторий пакетов AMD ROCm 7.2.1 для Windows](https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1/)
