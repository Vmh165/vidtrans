# Kiến trúc hệ thống (`ARCHITECTURE.md`)

## 1. Sơ đồ kiến trúc tổng thể

```mermaid
flowchart TD
    User["Người dùng (Windows GUI)"] --> App["App_dich_vid.py (AppTranslator)"]
    App -->|"1. Transcribe (Whisper small)"| Whisper1["openai-whisper"]
    App -->|"2. Batch Translate (zh-cn -> vi)"| GTrans["googletrans"]
    App -->|"3. Ghi file tạm"| TxtFile["tiengviet.txt"]
    App -->|"4. Gọi voice.run_voice_generation()"| Voice["voice.py (edge-tts)"]
    Voice -->|"Đọc"| TxtFile
    Voice -->|"Xuất từng câu"| AudioDir["voiceover_pro/ms_cau_*.mp3"]
    App -->|"5. Gọi ghepvid.auto_voice_over(video_path)"| Ghep["ghepvid.py (MoviePy + Whisper small)"]
    Ghep -->|"Đọc"| AudioDir
    Ghep -->|"Sử dụng"| FFmpeg["ffmpeg.exe / ffprobe.exe"]
    Ghep -->|"Xuất file tạm"| RawOut["DICH_<name>.mp4"]
    App -->|"6. Di chuyển vào"| OutDir["KET_QUA/DICH_<name>.mp4"]
    App -->|"7. cleanup()"| Cleanup["Xóa tiengviet.txt, sub_vi.srt, voiceover_pro/"]
```

## 2. Mối quan hệ phụ thuộc giữa các module

- `App_dich_vid.py` là điểm khởi chạy chính, import trực tiếp:
  - `voice` (`voice.py`)
  - `ghepvid` (`ghepvid.py`)
- `voice.py` hoạt động độc lập về mặt code, nhưng phụ thuộc quy ước file với `App_dich_vid.py` (`tiengviet.txt`) và `ghepvid.py` (`voiceover_pro/ms_cau_{i+1}.mp3`).
- `ghepvid.py` hoạt động độc lập ở mức import, nhưng phụ thuộc vào `voiceover_pro/ms_cau_{i+1}.mp3` do `voice.py` sinh ra và `ffmpeg.exe` cho `whisper` / `moviepy`.
- `main.py` là script CLI độc lập hoàn toàn, không được module nào khác import.
- `utils.py` là module tiện ích độc lập, hiện không được import ở bất kỳ đâu trong dự án.

## 3. Lưu ý kiến trúc đã xác minh

- **Trùng lặp xử lý Whisper:** Hiện tại `App_dich_vid.py` gọi `whisper.load_model("small")` + `model.transcribe(...)` để lấy text đi dịch, sau đó `ghepvid.auto_voice_over()` lại gọi `whisper.load_model("small")` + `model.transcribe(...)` lần thứ hai trên cùng file video để lấy lại mốc thời gian `segments`.
- **Giao tiếp dữ liệu qua hệ thống file (File-based IPC):** Giữa bước dịch (`App_dich_vid.py`), bước tạo giọng (`voice.py`) và bước ghép (`ghepvid.py`), dữ liệu được truyền qua thư mục làm việc hiện tại (`tiengviet.txt` và `voiceover_pro/`).
