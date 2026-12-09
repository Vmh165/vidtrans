import os
import whisper
from moviepy.video.io.VideoFileClip import VideoFileClip
from moviepy.audio.io.AudioFileClip import AudioFileClip
from moviepy.audio.AudioClip import CompositeAudioClip
import moviepy.audio.fx.all as afx

def auto_voice_over(video_input_path):
    audio_folder = "voiceover_pro"
    
    # Lấy tên file gốc để tạo tên file đầu ra
    base_name = os.path.basename(video_input_path).split('.')[0]
    current_dir = os.path.dirname(os.path.abspath(__file__))
    video_output = os.path.join(current_dir, f"DICH_{base_name}.mp4")

    print(f"--- 1. Đang lấy lại mốc thời gian từ Whisper cho: {video_input_path} ---")
    # Sử dụng model small đồng bộ với App chính để trích xuất mốc thời gian chuẩn nhất
    model = whisper.load_model("small")
    result = model.transcribe(video_input_path, fp16=False, language="zh")
    segments = result['segments']

    print("--- 2. Đang xử lý video... ---")
    video = VideoFileClip(video_input_path)
    audio_clips = []
    
    if video.audio is not None:
        print("--- Đang giảm âm lượng nhạc nền... ---")
        original_audio = video.audio.fx(afx.volumex, 0.15)
        audio_clips.append(original_audio)

    print("--- 3. Đang khớp từng đoạn voice theo dòng thời gian động... ---")
    
    # Biến con trỏ theo dõi dòng thời gian thực tế của tiếng Việt
    current_timeline = 0.0 

    for i, seg in enumerate(segments):
        # Đồng bộ đúng định dạng tên file bạn đang tạo ra: ms_cau_1.mp3, ms_cau_2.mp3...
        audio_path = f"{audio_folder}/ms_cau_{i+1}.mp3"
        
        if os.path.exists(audio_path) and os.path.getsize(audio_path) > 0:
            try:
                voice = AudioFileClip(audio_path)
                
                # --- THUẬT TOÁN DÒNG THỜI GIAN ĐỘNG (BẢO VỆ CHÈN CHỮ) ---
                # Mốc bắt đầu lý tưởng là mốc của Whisper (seg['start'])
                # Nhưng nếu con trỏ thực tế (current_timeline) lớn hơn mốc lý tưởng (câu trước chưa đọc xong),
                # thì câu sau bắt buộc phải bắt đầu từ current_timeline để không đè chữ.
                start_time = max(seg['start'], current_timeline)
                
                try:
                    voice = voice.with_start(start_time)
                except AttributeError:
                    voice = voice.set_start(start_time)
                
                audio_clips.append(voice)
                print(f"✅ Đã khớp câu {i+1}: Gốc {seg['start']:.2f}s -> Thực tế phát {start_time:.2f}s (Dài {voice.duration:.2f}s)")
                
                # Cập nhật lại con trỏ thời gian = Mốc bắt đầu + Thời lượng nói câu này + 0.2s nghỉ tự nhiên
                current_timeline = start_time + voice.duration + 0.2
                
            except Exception as e:
                print(f"⏩ Bỏ qua câu {i+1} do lỗi định dạng audio: {e}")
        else:
            print(f"⏩ Thiếu hoặc trống file audio câu {i+1}")
            # Nếu thiếu câu này, con trỏ thời gian nhảy tới mốc tiếp theo của Whisper
            current_timeline = seg['end']

    print(f"--- 4. Đang nén video: {video_output} ---")
    final_audio = CompositeAudioClip(audio_clips)
    
    try:
        final_video = video.with_audio(final_audio)
    except AttributeError:
        final_video = video.set_audio(final_audio)

    # Đảm bảo video đầu ra không bị kéo dài vô tận nếu audio tiếng Việt bị tràn giờ quá nhiều so với clip gốc
    final_video = final_video.set_duration(video.duration)

    final_video.write_videofile(
        video_output, 
        codec="libx264", 
        audio_codec="aac", 
        temp_audiofile='temp-audio.m4a', 
        remove_temp=True,
        logger=None # Tắt log bar của MoviePy để tránh làm đơ giao diện CustomTkinter
    )
    
    # Giải phóng tài nguyên hệ thống để dọn dẹp file không bị dính lỗi PermissionError
    video.close()
    final_audio.close()
    
    print(f"✨ XUẤT VIDEO THÀNH CÔNG: {video_output}")
    return video_output
    audio_folder = "voiceover_pro"
    # Lấy tên file gốc để tạo tên file đầu ra
    base_name = os.path.basename(video_input_path).split('.')[0]
    current_dir = os.path.dirname(os.path.abspath(__file__))
    video_output = os.path.join(current_dir, f"DICH_{base_name}.mp4")

    print(f"--- 1. Đang lấy lại mốc thời gian từ Whisper cho: {video_input_path} ---")
    model = whisper.load_model("tiny")
    result = model.transcribe(video_input_path, fp16=False)
    segments = result['segments']

    print("--- 2. Đang xử lý video... ---")
    video = VideoFileClip(video_input_path)
    audio_clips = []
    
    if video.audio is not None:
        print("--- Đang giảm âm lượng nhạc nền... ---")
        original_audio = video.audio.fx(afx.volumex, 0.15)
        audio_clips.append(original_audio)

    print("--- 3. Đang khớp từng đoạn voice... ---")
    for i, seg in enumerate(segments):
        audio_path = f"{audio_folder}/ms_cau_{i+1}.mp3"
        
        if os.path.exists(audio_path) and os.path.getsize(audio_path) > 0:
            try:
                voice = AudioFileClip(audio_path)
                try:
                    voice = voice.with_start(seg['start'])
                except AttributeError:
                    voice = voice.set_start(seg['start'])
                audio_clips.append(voice)
                print(f"✅ Đã khớp câu {i+1} vào {seg['start']:.2f}s")
            except Exception as e:
                print(f"⏩ Bỏ qua câu {i+1} do lỗi định dạng audio.")
        else:
            print(f"⏩ Thiếu hoặc trống file audio câu {i+1}")

    print(f"--- 4. Đang nén video: {video_output} ---")
    final_audio = CompositeAudioClip(audio_clips)
    
    try:
        final_video = video.with_audio(final_audio)
    except AttributeError:
        final_video = video.set_audio(final_audio)

    final_video.write_videofile(video_output, codec="libx264", audio_codec="aac", temp_audiofile='temp-audio.m4a', remove_temp=True)
    
    video.close()
    print(f"✨ XUẤT VIDEO THÀNH CÔNG: {video_output}")
    return video_output