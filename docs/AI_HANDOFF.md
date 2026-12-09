# Tài liệu bàn giao AI Agent (`AI_HANDOFF.md`)

> Tài liệu này tổng hợp đầy đủ trạng thái thực tế của dự án `dichvid` dựa trên mã nguồn và kết quả kiểm tra trực tiếp trong workspace, giúp AI Agent tiếp theo tiếp nhận ngay mà không cần khảo sát lại từ đầu.

## 1. Mục đích dự án

Ứng dụng desktop Windows bằng Python tự động dịch video tiếng Trung sang thuyết minh tiếng Việt:
`Video đầu vào` → `Whisper (zh)` → `Google Translate (zh-cn -> vi)` → `Edge TTS (vi-VN-NamMinhNeural)` → `MoviePy trộn audio + dòng thời gian động` → `KET_QUA/DICH_<tên>.mp4`.

## 2. Kiến trúc & Điểm khởi chạy

- **Entry point chính:** `App_dich_vid.py` (`class AppTranslator(ctk.CTk)`).
- **Entry point phụ (CLI thử nghiệm):** `main.py` (đọc `inputvid.mp4`, xuất `noidung_trung.txt` bằng Whisper `tiny`).
- **Module con được import bởi `App_dich_vid.py`:**
  - `voice.py` → hàm `run_voice_generation()` (chạy `generate_voice_internal()` qua `asyncio`).
  - `ghepvid.py` → hàm `auto_voice_over(video_input_path)`.
- **Module chưa dùng:** `utils.py` (`download_translate_model()`, `translate_offline(text)` dùng `argostranslate`).
- **Build config:** `App_dich_vid.spec` (PyInstaller).

## 3. Công nghệ & Môi trường đã xác minh

- **Python:** `3.14.5` (`.venv`)
- **Packages đã cài và import thành công:**
  - `customtkinter==5.2.2`
  - `openai-whisper==20250625` (cùng `torch==2.12.0`)
  - `googletrans==3.1.0a0`
  - `edge-tts==7.2.8`
  - `moviepy==1.0.3` (cùng `imageio==2.37.3`, `numpy==2.4.6`)
  - `pyinstaller==6.20.0`
- **Package chưa cài:** `argostranslate` (`ModuleNotFoundError` khi import `utils.py`).
- **Binary ngoài:** `ffmpeg.exe` và `ffprobe.exe` nằm ở thư mục gốc (được `.gitignore` bỏ qua).

## 4. Luồng dữ liệu thực tế

1. `App_dich_vid.py` chạy `whisper.load_model("small")` và `model.transcribe(self.selected_video, fp16=False, language="zh")`.
2. Dịch batch `chinese_texts` qua `googletrans.Translator().translate(..., src='zh-cn', dest='vi')`, ghi từng dòng vào `tiengviet.txt`.
3. `voice.run_voice_generation()` đọc `tiengviet.txt`, xuất từng câu thành `voiceover_pro/ms_cau_{i+1}.mp3` (giọng `vi-VN-NamMinhNeural`, `rate="+20%"`, retry 5 lần, fallback file `0 byte`).
4. `ghepvid.auto_voice_over(self.selected_video)` tải lại Whisper `small` và `transcribe` lại video gốc, giảm âm lượng audio gốc còn `0.15`, đặt từng clip voice theo `start_time = max(seg['start'], current_timeline)` và `current_timeline = start_time + voice.duration + 0.2`, trộn bằng `CompositeAudioClip`, cắt theo `video.duration`, xuất `DICH_<base_name>.mp4`.
5. `App_dich_vid.py` chuyển file kết quả vào `KET_QUA/` và gọi `cleanup()` xóa `tiengviet.txt`, `sub_vi.srt`, `voiceover_pro/`.

## 5. Lệnh kiểm tra nhanh

```powershell
# Kiểm tra cú pháp
.\.venv\Scripts\python.exe -m py_compile App_dich_vid.py ghepvid.py voice.py main.py utils.py

# Kiểm tra import các thư viện cốt lõi
.\.venv\Scripts\python.exe -c "import customtkinter, whisper, googletrans, edge_tts, moviepy; print('OK')"
```

## 6. Những vấn đề tồn tại đã xác minh

1. **`ghepvid.py` dòng 94–144 là dead code:** Nằm sau `return video_output` ở dòng 93 (lỗi `Nimport os` ở dòng 1 đã được sửa thành `import os`).
3. **Whisper chạy 2 lần:** Cả `App_dich_vid.py` và `ghepvid.py` đều gọi `whisper.load_model("small")` + `transcribe` trên cùng video.
4. **Thread-safety:** `App_dich_vid.py` cập nhật UI `customtkinter` trực tiếp từ thread nền thay vì `self.after(...)`.
5. **Rủi ro lệch câu khi dịch có xuống dòng:** `voice.py` tách câu theo dòng trong `tiengviet.txt`.
6. **Không có `pip` trong `.venv`:** `.venv\Scripts\python.exe -m pip` báo `No module named pip`.

## 7. Khu vực không được tùy tiện sửa

- Không nâng cấp `moviepy==1.0.3` lên bản 2.x nếu không cập nhật lại API `moviepy.audio.fx.all` trong `ghepvid.py`.
- Không thay đổi quy ước tên file `tiengviet.txt` và `voiceover_pro/ms_cau_{i+1}.mp3` chỉ ở 1 file mà bỏ quên file còn lại.
- Không xóa `.gitignore` bảo vệ `ffmpeg.exe`, `ffprobe.exe`, `ttbt/`, `KET_QUA/`, `.venv/`.

## 8. Công việc tiếp theo đề xuất

1. Sửa `Nimport os` → `import os` và dọn dead code trong `ghepvid.py` (khi được chủ sở hữu cho phép).
2. Truyền `segments` trực tiếp từ `App_dich_vid.py` sang `ghepvid.auto_voice_over` để tránh chạy Whisper 2 lần.
3. Bổ sung `self.after(...)` cho các callback cập nhật UI từ thread nền.
4. Viết unit test cho thuật toán tính `start_time` và kiểm tra lệch dòng `tiengviet.txt`.
