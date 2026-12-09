# Thư viện & Phụ thuộc (`DEPENDENCIES.md`)

Môi trường đã xác minh trong `.venv`: **Python 3.14.5** (Windows).

## 1. Danh sách thư viện Python

| Gói | Phiên bản trong `.venv` | Vai trò | Module sử dụng |
| :--- | :--- | :--- | :--- |
| `customtkinter` | `5.2.2` | Giao diện desktop hiện đại trên nền Tkinter | `App_dich_vid.py` |
| `openai-whisper` | `20250625` | Nhận diện giọng nói (Speech-to-Text) | `App_dich_vid.py`, `ghepvid.py`, `main.py` |
| `torch` | `2.12.0` | Backend tính toán cho Whisper | Phụ thuộc của `openai-whisper` |
| `googletrans` | `3.1.0a0` | Dịch văn bản trực tuyến qua Google Translate | `App_dich_vid.py` |
| `edge-tts` | `7.2.8` | Chuyển văn bản tiếng Việt thành giọng đọc AI | `voice.py` |
| `moviepy` | `1.0.3` | Xử lý video, trộn audio, xuất file `.mp4` | `ghepvid.py` |
| `imageio` | `2.37.3` | Đọc/ghi khung hình media | Phụ thuộc của `moviepy`, `App_dich_vid.spec` |
| `numpy` | `2.4.6` | Xử lý mảng số liệu audio/video | Phụ thuộc của `whisper`, `moviepy` |
| `pyinstaller` | `6.20.0` | Đóng gói ứng dụng thành file `.exe` | `App_dich_vid.spec` |
| `argostranslate` | *Chưa cài trong `.venv`* | Dịch offline Trung → Anh → Việt | `utils.py` (không dùng trong app chính) |

## 2. Công cụ nhị phân bên ngoài (External Binaries)

- **`ffmpeg.exe`** và **`ffprobe.exe`**: Bắt buộc phải có ở thư mục gốc dự án hoặc trong `PATH` hệ thống để `openai-whisper` giải mã âm thanh và `moviepy` render video.
- Trong thư mục cục bộ hiện có `ffmpeg.exe` (~223.7 MB), `ffprobe.exe` (~223.5 MB) và thư mục `ffmpeg-2026-04-01-git-eedf8f0165-full_build/`. Tất cả được loại trừ khỏi Git qua `.gitignore` vì vượt giới hạn 100 MB/file của GitHub.
