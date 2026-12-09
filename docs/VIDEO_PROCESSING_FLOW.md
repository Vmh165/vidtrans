# Luồng xử lý video thực tế (`VIDEO_PROCESSING_FLOW.md`)

1. **Chọn video & cấu hình thông số (`AppTranslator` - Main Thread):**
   - Người dùng chọn file (`.mp4`, `.avi`, `.mkv`, `.mov`) và điều chỉnh 3 thanh trượt: tốc độ giọng đọc (`-50%`..`+100%`, mặc định `+20%`), âm lượng thuyết minh (`10%`..`200%`, mặc định `100%`), âm lượng âm thanh gốc (`0%`..`100%`, mặc định `15%`).
   - Khi nhấn **BẮT ĐẦU DỊCH**, `is_processing = True` và toàn bộ nút/thanh trượt bị khóa.

2. **Nhận dạng tiếng Trung (Worker Thread):**
   - Nạp `whisper.load_model("small")` và chạy `model.transcribe(video_path, fp16=False, language="zh", condition_on_previous_text=False)` để giảm hiện tượng lặp ảo giác (hallucination loop).
   - `filter_valid_segments()` loại bỏ các đoạn rỗng trước khi dịch.

3. **Dịch thuật độc lập từng câu & log đối chiếu:**
   - `translate_segments()` dịch từng câu riêng lẻ qua `googletrans` (`zh-cn` → `vi`) với tối đa 3 lần thử lại, chuẩn hóa ký tự xuống dòng thành khoảng trắng, ghi bảng log `STT | Nội dung tiếng Trung | Nội dung tiếng Việt | Trạng thái`.
   - Nếu dịch thất bại sau khi thử lại, ném `RuntimeError` thay vì thay bằng từ mặc định.
   - Ghi danh sách câu dịch vào `tiengviet.txt` (UTF-8).

4. **Tạo giọng đọc AI (`voice.py`):**
   - `run_voice_generation()` xóa sạch thư mục `voiceover_pro/` cũ, tạo lại từng file `ms_cau_{idx}.mp3` bằng `edge_tts` (`vi-VN-NamMinhNeural`, tốc độ `format_rate(rate_percent)`).
   - Nếu một câu lỗi mạng cả 5 lần thử, ghi file 0 byte để giữ đúng chỉ số câu.

5. **Ghép video & xuất phụ đề SRT (`ghepvid.py`):**
   - `auto_voice_over()` nhận trực tiếp `valid_segments`, không chạy lại Whisper.
   - Hỗ trợ video không có audio gốc (`video.audio is None`), bỏ qua MP3 0 byte/lỗi, áp dụng `voice_volume` và `bg_volume`.
   - Tính `start_time = max(seg_start, current_timeline)` và `current_timeline = start_time + duration + 0.2`.
   - Xuất trực tiếp `KET_QUA/DICH_<base_name>.mp4` (`os.path.splitext` hỗ trợ tên nhiều dấu chấm).
   - `write_srt_file()` xuất `KET_QUA/DICH_<base_name>.srt` theo timestamp gốc của Whisper (`HH:MM:SS,mmm --> HH:MM:SS,mmm`, UTF-8).

6. **Dọn dẹp (`finally`):**
   - Xóa `tiengviet.txt`, `voiceover_pro/` và mở khóa lại giao diện trên main thread.
