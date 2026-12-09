# Kiến trúc hệ thống (`ARCHITECTURE.md`)

## 1. Sơ đồ kiến trúc sau khi tối ưu

```mermaid
flowchart TD
    User["Người dùng (Windows GUI)"] --> App["App_dich_vid.py (AppTranslator - Main Thread)"]
    App -->|"Worker Thread + self.after()"| Whisper["openai-whisper (small, condition_on_previous_text=False)"]
    Whisper -->|"valid_segments (lọc đoạn rỗng)"| Translate["translate_segments() - googletrans từng câu + retry"]
    Translate -->|"Ghi 1-1"| TxtFile["tiengviet.txt"]
    Translate -->|"Tạo phụ đề UTF-8"| SRT["KET_QUA/DICH_<name>.srt"]
    App -->|"voice.run_voice_generation(rate_percent)"| Voice["voice.py (edge-tts)"]
    Voice -->|"Đọc"| TxtFile
    Voice -->|"Dọn cũ & xuất mới"| AudioDir["voiceover_pro/ms_cau_*.mp3"]
    App -->|"auto_voice_over(segments=valid_segments, bg_volume, voice_volume)"| Ghep["ghepvid.py (MoviePy)"]
    Ghep -->|"Đọc"| AudioDir
    Ghep -->|"Sử dụng"| FFmpeg["ffmpeg.exe / ffprobe.exe"]
    Ghep -->|"Xuất trực tiếp"| OutMP4["KET_QUA/DICH_<name>.mp4"]
    App -->|"finally: cleanup_temp()"| Cleanup["Xóa tiengviet.txt & voiceover_pro/"]
```

## 2. Cải tiến kiến trúc đã thực hiện

- **Tái sử dụng Whisper `segments`:** `App_dich_vid.py` truyền thẳng `valid_segments` sang `ghepvid.auto_voice_over()`, loại bỏ lần chạy Whisper thứ hai.
- **Đa luồng an toàn (Thread-safety):** Toàn bộ cập nhật UI (`progress_bar`, `info_box`, `status_var`, `messagebox`, trạng thái nút/slider) được điều phối qua `safe_ui()` dùng `self.after(0, ...)` kèm kiểm tra `_is_closing` và `winfo_exists()`.
- **Đồng bộ chỉ số 1-1:** Các bước `filter_valid_segments()` → `translate_segments()` → `voice.py` → `ghepvid.py` → `write_srt_file()` dùng chung một danh sách đoạn đã lọc, tránh lệch thứ tự câu và tránh tái sử dụng nhầm bản dịch.
- **Tài nguyên MoviePy & đường dẫn:** `APP_DIR` làm gốc cho `KET_QUA/` và file tạm; `os.path.splitext` hỗ trợ tên file nhiều dấu chấm; đóng clip trong `try...finally`.
