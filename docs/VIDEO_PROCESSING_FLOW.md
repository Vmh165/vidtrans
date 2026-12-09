# Luồng xử lý video thực tế (`VIDEO_PROCESSING_FLOW.md`)

Tài liệu này mô tả chính xác luồng xử lý được cài đặt trong `App_dich_vid.py`, `voice.py` và `ghepvid.py` (không suy đoán tính năng ngoài mã nguồn).

## 1. Luồng xử lý chính trong `App_dich_vid.py`

Khi người dùng chọn video (`self.selected_video`) và nhấn nút **BẮT ĐẦU DỊCH**, `start_thread()` khởi chạy `full_process_logic()` trong một thread nền:

1. **Bước 1 — Khởi tạo Whisper (10%):**
   - Nạp model `whisper.load_model("small")`.
2. **Bước 2 — Nhận diện giọng nói (20% → 40%):**
   - Gọi `model.transcribe(self.selected_video, fp16=False, language="zh")`.
   - Lấy danh sách `segments = result['segments']`. Nếu `len(segments) == 0`, ném ngoại lệ dừng quy trình.
   - *Lưu ý:* Dự án **không** tách file audio riêng trước khi đưa vào Whisper; Whisper tự gọi FFmpeg nội bộ để đọc luồng âm thanh từ file video.
3. **Bước 3 — Dịch thuật văn bản (40% → 60%):**
   - Trích `chinese_texts = [seg['text'] for seg in segments]`.
   - Gửi 1 lần gọi batch `translator.translate(chinese_texts, src='zh-cn', dest='vi')`.
   - Ghi từng câu đã dịch thành từng dòng vào `tiengviet.txt` (UTF-8).
   - *Lưu ý:* Dự án **không** tạo file phụ đề `.srt` hay chèn hardsub vào video (dù `cleanup()` có kiểm tra xóa `sub_vi.srt` nếu tồn tại).
4. **Bước 4 — Tạo giọng đọc AI (60% → 80%):**
   - Gọi `voice.run_voice_generation()`.
   - Tạo event loop mới (`asyncio.new_event_loop()`), đọc từng dòng không rỗng trong `tiengviet.txt`.
   - Với mỗi dòng `i`, gọi `edge_tts.Communicate(text, "vi-VN-NamMinhNeural", rate="+20%")` và lưu thành `voiceover_pro/ms_cau_{i+1}.mp3`.
   - Thử lại tối đa 5 lần (nghỉ 1 giây mỗi lần) nếu lỗi mạng; nếu thất bại cả 5 lần, ghi file rỗng `0 byte` để tránh crash.
5. **Bước 5 — Ghép âm thanh & xuất video (80% → 95%):**
   - Gọi `ghepvid.auto_voice_over(self.selected_video)`:
     - Tải lại `whisper.load_model("small")` và chạy lại `transcribe(..., fp16=False, language="zh")` để lấy `segments`.
     - Mở video bằng `VideoFileClip(video_input_path)`.
     - Nếu có audio gốc, giảm âm lượng còn `0.15` (`afx.volumex, 0.15`).
     - Duyệt từng `seg`: kiểm tra `voiceover_pro/ms_cau_{i+1}.mp3` tồn tại và `getsize > 0`.
     - Tính mốc phát theo **thuật toán dòng thời gian động**:
       `start_time = max(seg['start'], current_timeline)`
       `current_timeline = start_time + voice.duration + 0.2`
     - Trộn tất cả track bằng `CompositeAudioClip`, cắt thời lượng theo `video.duration` (`set_duration(video.duration)`).
     - Xuất `DICH_<base_name>.mp4` với codec video `libx264`, audio `aac`, file tạm `temp-audio.m4a` (`remove_temp=True`, `logger=None`).
   - Di chuyển file xuất ra vào `KET_QUA/DICH_<base_name>.mp4`.
6. **Bước 6 — Dọn dẹp (100%):**
   - `cleanup()` xóa `tiengviet.txt`, `sub_vi.srt` (nếu có) và toàn bộ thư mục `voiceover_pro/`.
