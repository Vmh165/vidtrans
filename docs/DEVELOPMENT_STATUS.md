# Trạng thái phát triển (`DEVELOPMENT_STATUS.md`)

## 1. Chức năng đã hoàn thành (theo mã nguồn hiện có)

- Giao diện desktop `AppTranslator` (`App_dich_vid.py`) với chọn file, thanh tiến trình, khung log, nút thoát.
- Pipeline dịch hàng loạt với `googletrans` (`zh-cn` → `vi`).
- Pipeline sinh giọng đọc `edge_tts` (`voice.py`) có cơ chế retry 5 lần và fallback file rỗng `0 byte`.
- Thuật toán dòng thời gian động trong `ghepvid.py` (`start_time = max(seg['start'], current_timeline)`) giúp tránh đọc đè câu.
- Script trích xuất text tiếng Trung độc lập (`main.py`).
- Cơ chế dọn dẹp file tạm `cleanup()` trong `App_dich_vid.py`.

## 2. Chức năng đang hoạt động nhưng cần kiểm tra thực tế

- Toàn bộ luồng end-to-end khi chọn video thực tế (chưa chạy thử nghiệm end-to-end trong phiên audit này do phụ thuộc mạng cho `googletrans` / `edge-tts` và lỗi cú pháp ở `ghepvid.py`).
- Đóng gói PyInstaller qua `App_dich_vid.spec`.

## 3. Chức năng chưa hoàn thành / Chưa tích hợp

- Dịch offline bằng `argostranslate` trong `utils.py` (chưa được import vào `App_dich_vid.py`, và gói `argostranslate` chưa được cài trong `.venv`).
- Xuất phụ đề `.srt` (hàm `cleanup()` có nhắc tới `sub_vi.srt` nhưng chưa có code nào sinh file này).

## 4. Lỗi đã biết (Verified Bugs)

1. **[Đã sửa] Lỗi cú pháp ở `ghepvid.py` dòng 1:**
   - Trước đây ghi `Nimport os`, đã sửa thành `import os` và vượt qua `py_compile`.
2. **[Code thừa] Dead code ở `ghepvid.py` dòng 94–144:**
   - Sau lệnh `return video_output` ở dòng 93 vẫn còn đoạn code phiên bản cũ (dùng `whisper.load_model("tiny")`, không có dòng thời gian động).

## 5. Vấn đề cần xử lý trong tương lai

- **Chạy Whisper 2 lần cho cùng 1 video:** `App_dich_vid.py` chạy `whisper.load_model("small")` + `transcribe`, sau đó `ghepvid.auto_voice_over()` lại load model và `transcribe` lại từ đầu. Nên truyền thẳng `segments` từ `App_dich_vid.py` sang `ghepvid.auto_voice_over(video_path, segments)`.
- **Cập nhật Tkinter UI từ worker thread:** `full_process_logic()` gọi trực tiếp `self.update_progress`, `self.log`, `self.status_var.set`, `messagebox` từ thread nền thay vì `self.after(0, ...)`, có thể gây treo hoặc lỗi UI trên một số hệ thống.
- **Lệch số dòng giữa `tiengviet.txt` và `segments`:** Nếu kết quả dịch chứa ký tự xuống dòng `\n`, `voice.py` đọc theo `readlines()` sẽ tạo ra nhiều file `ms_cau_*.mp3` hơn số `segments`, làm lệch lời thoại khi ghép.
- **Tương thích MoviePy:** `ghepvid.py` có dùng `try/except AttributeError` giữa `with_start`/`set_start` và `with_audio`/`set_audio` (do chuyển giao MoviePy 1.x/2.x), nhưng `afx.volumex` và `set_duration` vẫn theo API MoviePy 1.0.3 (`moviepy==1.0.3` đang cài trong `.venv`).
