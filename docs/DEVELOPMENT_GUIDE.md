# Hướng dẫn phát triển tiếp (`DEVELOPMENT_GUIDE.md`)

## 1. Thiết lập môi trường phát triển

```powershell
# 1. Kích hoạt môi trường ảo có sẵn (hoặc tạo mới)
.\.venv\Scripts\Activate.ps1

# 2. Kiểm tra cú pháp toàn bộ file Python
.\.venv\Scripts\python.exe -m py_compile App_dich_vid.py ghepvid.py voice.py main.py utils.py
```

Đảm bảo `ffmpeg.exe` và `ffprobe.exe` nằm tại thư mục gốc dự án trước khi chạy thử nghiệm video.

## 2. Quy tắc khi chỉnh sửa code

- **Giữ nguyên cấu trúc file tạm hoặc cập nhật đồng bộ:** `App_dich_vid.py`, `voice.py` và `ghepvid.py` đang dùng chung tên file `tiengviet.txt` và thư mục `voiceover_pro/ms_cau_<stt>.mp3`. Nếu đổi tên ở một nơi, phải sửa cả 3 file.
- **Không commit file nặng hoặc dữ liệu cá nhân:** Luôn kiểm tra `git status` trước khi commit để chắc chắn `.venv/`, `ttbt/`, `KET_QUA/`, `ffmpeg.exe`, `dist/`, `build/` không bị theo dõi.
- **Cẩn trọng khi nâng cấp `moviepy`:** Dự án đang dùng `moviepy==1.0.3` (`moviepy.audio.fx.all`). Nâng cấp lên MoviePy 2.x sẽ làm hỏng import `moviepy.audio.fx.all` nếu chưa viết lại.

## 3. Các bước ưu tiên nên làm tiếp

1. Sửa lỗi `Nimport os` → `import os` tại dòng 1 của `ghepvid.py` và xóa đoạn dead code từ dòng 94–144.
2. Truyền tham số `segments` từ `App_dich_vid.py` vào `ghepvid.auto_voice_over` để giảm một nửa thời gian chạy Whisper.
3. Bọc các lệnh cập nhật UI trong `App_dich_vid.py` bằng `self.after(0, ...)` để đảm bảo thread-safety cho `customtkinter`.
4. Làm sạch ký tự `\n` trong từng câu dịch trước khi ghi vào `tiengviet.txt` (`translated_item.text.replace("\n", " ").strip()`).
