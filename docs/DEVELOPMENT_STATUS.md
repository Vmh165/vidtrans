# Trạng thái phát triển (`DEVELOPMENT_STATUS.md`)

## 1. Chức năng đã hoàn thành & kiểm thử unit test (11/11 Pass)

- Sửa lỗi cú pháp `Nimport os` → `import os` và dọn dead code dòng 94–144 trong `ghepvid.py`.
- Xử lý triệt để các nguyên nhân gây dịch lặp/lệch câu: bật `condition_on_previous_text=False` cho Whisper, lọc đoạn rỗng trước khi dịch, dịch độc lập từng câu có retry, chuẩn hóa `\n`, dọn `voiceover_pro/` trước mỗi lần sinh giọng đọc, và log bảng đối chiếu 1-1.
- Sửa lỗi đa luồng GUI trong `App_dich_vid.py`: mọi cập nhật widget/status/messagebox đi qua `self.after(0, ...)`, khóa chạy trùng qua `is_processing`, xử lý `WM_DELETE_WINDOW`.
- Tối ưu pipeline: truyền `valid_segments` từ `App_dich_vid.py` sang `ghepvid.auto_voice_over()`, đóng toàn bộ MoviePy clip trong `try...finally`, hỗ trợ video không có audio gốc và tên file nhiều dấu chấm.
- Hoàn thiện xuất phụ đề `KET_QUA/DICH_<tên>.srt` chuẩn UTF-8.
- Bổ sung thanh trượt tùy chỉnh tốc độ đọc, âm lượng thuyết minh và âm lượng âm thanh gốc.

## 2. Chức năng đã sửa nhưng chưa kiểm thử end-to-end thực tế

- Chạy toàn bộ GUI với video `.mp4` thật từ đầu đến cuối qua Whisper + Google Translate + Edge TTS + MoviePy:
  - Lý do: `.venv\Lib\site-packages\whisper\assets\` hiện thiếu file `multilingual.tiktoken`, nên `whisper.transcribe()` báo `FileNotFoundError` khi chạy trực tiếp trên `.venv` này.

## 3. Chức năng chưa hoàn thành / ngoài phạm vi

- Tích hợp dịch offline `argostranslate` trong `utils.py` (chưa cài gói `argostranslate`).
- Đóng gói lại file `.exe` mới bằng PyInstaller (`App_dich_vid.spec`).
