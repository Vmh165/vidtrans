# AI Video Translator (`dichvid`)

## Giới thiệu phần mềm

`dichvid` là ứng dụng desktop trên Windows viết bằng Python, tự động chuyển ngữ video tiếng Trung sang thuyết minh tiếng Việt: nhận diện giọng nói bằng **OpenAI Whisper**, dịch văn bản bằng **Google Translate** (`googletrans`), sinh giọng đọc tiếng Việt bằng **Microsoft Edge TTS** (`edge-tts`) và ghép âm thanh vào video gốc bằng **MoviePy**.

## Mục đích sử dụng

- Hỗ trợ dịch nhanh video tiếng Trung (`.mp4`, `.avi`, `.mkv`, `.mov`) sang video có lồng tiếng Việt.
- Tự động căn chỉnh thời gian phát giọng đọc tiếng Việt để hạn chế đọc đè câu, đồng thời giữ lại âm thanh gốc ở mức âm lượng nhỏ (15%).

## Các chức năng hiện có

- Giao diện desktop nền tối (`customtkinter`) với chọn file video, thanh tiến trình (`%`), hộp nhật ký thời gian thực và nút thoát.
- Nhận diện giọng nói tiếng Trung (`language="zh"`) bằng Whisper model `small`.
- Dịch hàng loạt các đoạn thoại từ `zh-cn` sang `vi`.
- Sinh file âm thanh `.mp3` từng câu với giọng `vi-VN-NamMinhNeural` (tốc độ `+20%`, thử lại tối đa 5 lần khi lỗi mạng).
- Trộn âm thanh và xuất video kết quả dạng `DICH_<tên_video>.mp4` vào thư mục `KET_QUA/`.
- Tự động xóa file tạm (`tiengviet.txt`, `sub_vi.srt`, thư mục `voiceover_pro/`) sau khi hoàn tất.

## Công nghệ sử dụng

- **Ngôn ngữ:** Python 3.14.5 (đã xác minh trong `.venv`)
- **GUI:** `customtkinter==5.2.2`
- **Speech-to-Text:** `openai-whisper==20250625` (trên nền `torch==2.12.0`)
- **Dịch thuật:** `googletrans==3.1.0a0`
- **Text-to-Speech:** `edge-tts==7.2.8`
- **Xử lý video/audio:** `moviepy==1.0.3`, `imageio==2.37.3`, `ffmpeg.exe` / `ffprobe.exe`
- **Đóng gói:** `pyinstaller==6.20.0` (`App_dich_vid.spec`)

## Hướng dẫn cài đặt

1. Tạo và kích hoạt môi trường ảo Python:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
2. Cài đặt các thư viện phụ thuộc:
   ```powershell
   pip install -r requirements.txt
   ```
3. Cài đặt **FFmpeg** cho Windows:
   - Đặt `ffmpeg.exe` và `ffprobe.exe` trực tiếp tại thư mục gốc dự án (cùng cấp với `App_dich_vid.py`), hoặc thêm vào biến môi trường `PATH` hệ thống.

## Hướng dẫn chạy

```powershell
python App_dich_vid.py
```

Hoặc chạy script thử nghiệm trích xuất phụ đề tiếng Trung (yêu cầu có file `inputvid.mp4` ở thư mục gốc):

```powershell
python main.py
```

## Cấu hình cần thiết

- Kết nối Internet (bắt buộc cho `googletrans` và `edge-tts`, cũng như tải model Whisper lần đầu).
- `ffmpeg.exe` và `ffprobe.exe` khả dụng trong thư mục dự án hoặc `PATH`.
- Không sử dụng file `.env` hay API key trả phí nào trong phiên bản hiện tại.

## Hướng dẫn sử dụng cơ bản

1. Mở ứng dụng bằng `python App_dich_vid.py`.
2. Nhấn **📁 CHỌN VIDEO GỐC** để chọn file video (`.mp4`, `.avi`, `.mkv`, `.mov`).
3. Nhấn **🚀 BẮT ĐẦU DỊCH** và theo dõi tiến trình tại thanh `%` và khung nhật ký.
4. Sau khi hoàn thành, nhận video kết quả trong thư mục `KET_QUA/`.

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
