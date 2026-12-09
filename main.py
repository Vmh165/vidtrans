import os
import whisper

# Ép đường dẫn FFmpeg (đảm bảo ffmpeg.exe nằm cùng thư mục)
current_dir = os.path.dirname(os.path.realpath(__file__))
os.environ["PATH"] = current_dir + os.pathsep + os.environ["PATH"]

video_path = "inputvid.mp4"

if not os.path.exists(video_path):
    print(f"❌ Không tìm thấy file {video_path}")
else:
    print("--- 1. Đang khởi động AI Whisper... ---")
    model = whisper.load_model("tiny")

    print("--- 2. Đang trích xuất tiếng Trung (Vui lòng chờ)... ---")
    result = model.transcribe(video_path, fp16=False)
    
    # Lưu toàn bộ văn bản tiếng Trung vào file txt
    with open("noidung_trung.txt", "w", encoding="utf-8") as f:
        for seg in result['segments']:
            f.write(f"{seg['text']}\n")
            
    print("✅ XONG! Bạn hãy mở file 'noidung_trung.txt' vừa xuất hiện để copy.")