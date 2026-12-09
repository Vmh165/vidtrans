# AI Video Translator (`VidTrans` / `dichvid`)

## Giới thiệu phần mềm

`VidTrans` (`dichvid`) là ứng dụng desktop trên Windows viết bằng Python, tự động chuyển ngữ video tiếng Trung sang thuyết minh và phụ đề tiếng Việt: nhận diện giọng nói bằng **OpenAI Whisper**, dịch văn bản từng câu độc lập bằng **Google Translate** (`googletrans`), sinh giọng đọc tiếng Việt bằng **Microsoft Edge TTS** (`edge-tts`) và ghép âm thanh vào video gốc bằng **MoviePy** kèm xuất phụ đề `.srt`.

## Mục đích sử dụng

- Hỗ trợ dịch nhanh video tiếng Trung (`.mp4`, `.avi`, `.mkv`, `.mov`) sang video MP4 có lồng tiếng Việt và file phụ đề `.srt`.
- Tự động căn chỉnh thời gian phát giọng đọc tiếng Việt để tránh đọc đè câu, đồng thời giữ lại âm thanh gốc ở mức âm lượng nhỏ hơn (mặc định 15%).

## Các chức năng hiện có

- Giao diện desktop nền tối (`customtkinter`) cập nhật thread-safe qua `self.after(0, ...)`, khóa nút khi đang xử lý để tránh chạy trùng.
- Nhận diện giọng nói tiếng Trung (`language="zh"`, `condition_on_previous_text=False`) bằng Whisper model `small`, lọc bỏ đoạn rỗng.
- Dịch độc lập từng câu thoại (`zh-cn` → `vi`) kèm cơ chế retry và bảng log đối chiếu 1-1 (`STT | Tiếng Trung | Tiếng Việt | Trạng thái`).
- Sinh file âm thanh `.mp3` từng câu với giọng `vi-VN-NamMinhNeural` (tùy chỉnh tốc độ `-50%` đến `+100%`, mặc định `+20%`).
- Trộn âm thanh với tùy chỉnh âm lượng giọng thuyết minh (`10%`–`200%`, mặc định `100%`) và âm lượng gốc (`0%`–`100%`, mặc định `15%`), tái sử dụng `segments` từ lần chạy Whisper đầu tiên.
- Xuất đồng thời video `KET_QUA/DICH_<tên_video>.mp4` và phụ đề `KET_QUA/DICH_<tên_video>.srt` (UTF-8).
- Tự động xóa file tạm (`tiengviet.txt`, `voiceover_pro/`) trong `finally`.

## Công nghệ sử dụng

- **Ngôn ngữ:** Python 3.14.5 (đã xác minh trong `.venv`)
- **GUI:** `customtkinter==5.2.2`
- **Speech-to-Text:** `openai-whisper==20250625` (trên nền `torch==2.12.0`)
- **Dịch thuật:** `googletrans==3.1.0a0`
- **Text-to-Speech:** `edge-tts==7.2.8`
- **Xử lý video/audio:** `moviepy==1.0.3`, `imageio==2.37.3`, `ffmpeg.exe` / `ffprobe.exe`
- **Đóng gói:** `pyinstaller==6.20.0` (`App_dich_vid.spec`)

## Hướng dẫn cài đặt & chạy

1. Kích hoạt môi trường ảo `.venv` và cài thư viện từ `requirements.txt`.
2. Đặt `ffmpeg.exe` và `ffprobe.exe` tại thư mục gốc dự án (cùng cấp `App_dich_vid.py`) hoặc trong `PATH`.
3. Chạy ứng dụng:
   ```powershell
   .\.venv\Scripts\python.exe App_dich_vid.py
   ```
4. Chạy bộ kiểm thử đơn vị (`unittest`, dùng mock không phụ thuộc mạng):
   ```powershell
   .\.venv\Scripts\python.exe -m unittest discover -s tests -v
   ```

## Tài liệu kỹ thuật (`docs/`)

- [Tổng quan dự án](docs/PROJECT_OVERVIEW.md)
- [Kiến trúc hệ thống](docs/ARCHITECTURE.md)
- [Bản đồ mã nguồn](docs/CODEBASE_MAP.md)
- [Luồng xử lý video thực tế](docs/VIDEO_PROCESSING_FLOW.md)
- [Thư viện & Phụ thuộc](docs/DEPENDENCIES.md)
- [Bảo mật](docs/SECURITY.md)
- [Trạng thái phát triển](docs/DEVELOPMENT_STATUS.md)
- [Hướng dẫn phát triển tiếp](docs/DEVELOPMENT_GUIDE.md)
- [Tài liệu bàn giao AI Agent](docs/AI_HANDOFF.md)
