# Tài liệu bàn giao AI Agent (`AI_HANDOFF.md`)

## 1. Mục đích & Kiến trúc tổng thể

`VidTrans` (`dichvid`) là ứng dụng desktop Windows (Python 3.14.5, `customtkinter`) chuyển ngữ video tiếng Trung sang thuyết minh tiếng Việt và phụ đề `.srt`:
`Whisper (small, zh)` → `googletrans (từng câu + retry)` → `edge-tts (vi-VN-NamMinhNeural)` → `MoviePy (trộn audio + timeline động)` → `KET_QUA/DICH_<tên>.mp4` & `.srt`.

## 2. Các module quan trọng & Điểm khởi chạy

- **Entry point chính:** `App_dich_vid.py` (`AppTranslator`, `filter_valid_segments`, `translate_segments`).
- **Tạo giọng đọc:** `voice.py` (`run_voice_generation`, `generate_voice_internal`, `format_rate`).
- **Ghép video & SRT:** `ghepvid.py` (`auto_voice_over`, `write_srt_file`, `build_srt_content`, `format_srt_timestamp`, `compute_dynamic_timeline`).
- **Script phụ / chưa tích hợp:** `main.py` (CLI Whisper `tiny`), `utils.py` (`argostranslate`, chưa cài trong `.venv`).
- **Kiểm thử:** `tests/test_vidtrans.py` (`unittest`, dùng mock/fake, không phụ thuộc mạng).

## 3. Các quyết định kỹ thuật đã xác minh

1. **Chống lặp nội dung:** Whisper dùng `condition_on_previous_text=False`; `translate_segments()` dịch độc lập từng câu có retry và ném `RuntimeError` nếu thất bại (không fallback từ mặc định).
2. **Thread-safety:** Worker thread chỉ xử lý nặng; mọi cập nhật UI qua `safe_ui()` → `self.after(0, ...)`.
3. **Tối ưu Whisper:** `ghepvid.auto_voice_over()` nhận `segments=valid_segments` từ `App_dich_vid.py`, không load Whisper lần 2.
4. **Hằng số cấu hình tập trung:** Giới hạn và mặc định nằm tại `voice.py` (`DEFAULT_RATE_PERCENT=20`, `-50..100`) và `ghepvid.py` (`DEFAULT_BG_VOLUME=0.15`, `DEFAULT_VOICE_VOLUME=1.0`).

## 4. Lệnh cài đặt & kiểm thử

```powershell
# Kiểm tra cú pháp
.\.venv\Scripts\python.exe -m py_compile App_dich_vid.py ghepvid.py voice.py main.py utils.py tests\test_vidtrans.py

# Chạy bộ unit test (11 tests, không cần mạng)
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

> **Lưu ý môi trường:** Trên Windows, nếu chạy `unittest` trong môi trường sandbox chặn loopback socket, `asyncio.new_event_loop()` trong `voice.py` sẽ bị block tại `socket._fallback_socketpair`. Chạy ngoài sandbox hoàn tất trong ~0.02s.

## 5. Vấn đề còn tồn tại & Việc tiếp theo

- `.venv\Lib\site-packages\whisper\assets\` đang thiếu `multilingual.tiktoken` → cần cài lại/bổ sung asset cho `openai-whisper` trước khi chạy test end-to-end với video thật trên `.venv`.
- Khi sẵn sàng phát hành bản `.exe` mới, chạy lại PyInstaller với `App_dich_vid.spec`.
