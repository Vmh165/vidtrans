# Bản đồ mã nguồn (`CODEBASE_MAP.md`)

## 1. File mã nguồn & cấu hình ở thư mục gốc

| Đường dẫn | Vai trò | Trạng thái |
| :--- | :--- | :--- |
| `App_dich_vid.py` | Điểm khởi chạy chính (GUI `customtkinter`), điều phối toàn bộ pipeline dịch & lồng tiếng video | Hoạt động (phụ thuộc `ghepvid.py`) |
| `voice.py` | Đọc `tiengviet.txt`/`state.json`, gọi `edge_tts` tạo `ms_cau_*.mp3`, kiểm tra giải mã MP3 và chỉ tạo lại câu lỗi | Compile OK |
| `pipeline_state.py` | Quản lý thư mục `work/<video>/`, lưu `state.json` an toàn (atomic) và tổng hợp báo cáo | Đã tạo mới |
| `ghepvid.py` | Khớp audio tiếng Việt vào video bằng `moviepy` với thuật toán dòng thời gian động | Compile OK (còn dead code dòng 94–144) |
| `main.py` | Script CLI thử nghiệm: dùng Whisper `tiny` trích xuất lời thoại tiếng Trung từ `inputvid.mp4` ra `noidung_trung.txt` | Compile OK |
| `utils.py` | Hàm tải model và dịch offline Trung → Anh → Việt bằng `argostranslate` | Compile OK, **chưa cài `argostranslate`**, chưa được sử dụng |
| `App_dich_vid.spec` | Cấu hình PyInstaller đóng gói `App_dich_vid.py` thành bản phân phối trong `dist/` | Cấu hình build |
| `requirements.txt` | Danh sách thư viện Python của dự án | Đã tạo mới |
| `README.md` | Tài liệu giới thiệu và hướng dẫn sử dụng | Đã tạo/cập nhật |
| `.gitignore` | Bảo vệ file nhạy cảm, môi trường ảo, file build, FFmpeg và video nặng | Đã tạo mới |
| `auto_sync.ps1` | Script PowerShell theo dõi thay đổi để tự động commit & push | Đã tạo mới |
| `start_auto_sync.bat` | File batch chạy nhanh `auto_sync.ps1` trên Windows | Đã tạo mới |

## 2. Thư mục trong workspace

| Thư mục | Nội dung | Đưa lên Git? |
| :--- | :--- | :--- |
| `docs/` | Bộ tài liệu kỹ thuật dự án | **Có** |
| `.venv/` | Môi trường ảo Python 3.14.5 | **Không** (ignored) |
| `__pycache__/` | Bytecode Python biên dịch sẵn | **Không** (ignored) |
| `build/`, `dist/` | Sản phẩm build từ PyInstaller | **Không** (ignored) |
| `ffmpeg-2026-04-01-git-eedf8f0165-full_build/` | Bộ binary FFmpeg bản đầy đủ | **Không** (ignored) |
| `ttbt/` | 3 file video mẫu (`0513.mp4`, `0513(1).mp4`, `0513(2).mp4`) | **Không** (ignored) |
| `KET_QUA/` | Thư mục lưu video đầu ra `DICH_*.mp4` | **Không** (ignored) |
| `.vscode/` | Cấu hình IDE VS Code | **Không** (ignored) |
