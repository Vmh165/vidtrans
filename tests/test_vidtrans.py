import asyncio
import json
import os
import subprocess
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import App_dich_vid
import ghepvid
import pipeline_state
import voice


class FakeTranslator:
    """Translator giả lập để kiểm thử dịch độc lập, dịch ngữ cảnh và lỗi mạng."""

    def __init__(self, mapping=None, fail_on=None):
        self.mapping = mapping or {}
        self.fail_on = set(fail_on or [])
        self.calls = []

    def translate(self, text, src="zh-cn", dest="vi"):
        self.calls.append(text)
        if text in self.fail_on:
            raise ConnectionError("Simulated network error")
        if "\n" in text:
            lines = [self.mapping.get(part, f"VI:{part}") for part in text.splitlines()]
            return SimpleNamespace(text="\n".join(lines))
        return SimpleNamespace(text=self.mapping.get(text, f"VI:{text}"))


def make_valid_clip_factory(duration=1.5):
    class FakeAudioClip:
        def __init__(self, path):
            self.path = path
            self.duration = duration

        def get_frame(self, t):
            return [0.0, 0.0]

        def fx(self, fn, *args, **kwargs):
            return self

        def with_start(self, t):
            self.start = t
            return self

        def close(self):
            pass

    return FakeAudioClip


class TestTranslationAndPipeline(unittest.TestCase):
    def test_distinct_chinese_sentences_translate_independently(self):
        segments = [
            {"start": 0.0, "end": 1.5, "text": "你好"},
            {"start": 1.6, "end": 3.0, "text": "今天天气很好"},
            {"start": 3.2, "end": 4.5, "text": "电风扇"},
        ]
        fake = FakeTranslator({
            "你好": "Xin chào",
            "今天天气很好": "Hôm nay thời tiết rất đẹp",
            "电风扇": "Quạt điện",
        })
        valid_segs, records = App_dich_vid.translate_segments(
            segments, translator=fake, retry_delay=0.0, request_delay=0.0
        )
        self.assertEqual(len(valid_segs), 3)
        self.assertEqual([r["translated"] for r in records], [
            "Xin chào",
            "Hôm nay thời tiết rất đẹp",
            "Quạt điện",
        ])

    def test_short_segments_preserved_with_context_and_order(self):
        segments = [
            {"start": 0.0, "end": 1.0, "text": "你来了"},
            {"start": 1.0, "end": 1.5, "text": "好"},
            {"start": 1.6, "end": 2.5, "text": "我们走吧"},
        ]
        fake = FakeTranslator({
            "你来了": "Bạn đến rồi",
            "好": "Được",
            "我们走吧": "Chúng ta đi thôi",
        })
        valid_segs, records = App_dich_vid.translate_segments(
            segments, translator=fake, retry_delay=0.0, request_delay=0.0
        )
        self.assertEqual(len(valid_segs), 3)
        self.assertEqual([r["translated"] for r in records], ["Bạn đến rồi", "Được", "Chúng ta đi thôi"])
        self.assertEqual([r["stt"] for r in records], [1, 2, 3])

    def test_legitimate_identical_translations_preserved(self):
        segments = [
            {"start": 0.0, "end": 1.0, "text": "谢谢"},
            {"start": 1.2, "end": 2.0, "text": "谢谢"},
        ]
        fake = FakeTranslator({"谢谢": "Cảm ơn"})
        _, records = App_dich_vid.translate_segments(
            segments, translator=fake, retry_delay=0.0, request_delay=0.0
        )
        self.assertEqual([r["translated"] for r in records], ["Cảm ơn", "Cảm ơn"])

    def test_translation_network_error_raises_instead_of_fallback_word(self):
        segments = [
            {"start": 0.0, "end": 1.0, "text": "你好"},
            {"start": 1.2, "end": 2.0, "text": "坏了"},
        ]
        fake = FakeTranslator({"你好": "Xin chào"}, fail_on={"坏了"})
        with self.assertRaises(RuntimeError) as ctx:
            App_dich_vid.translate_segments(
                segments, translator=fake, max_retries=2, retry_delay=0.0, request_delay=0.0
            )
        self.assertIn("câu 2", str(ctx.exception))

    def test_empty_whisper_segments_raises(self):
        with self.assertRaises(ValueError):
            App_dich_vid.translate_segments([], translator=FakeTranslator(), retry_delay=0.0)
        with self.assertRaises(ValueError):
            App_dich_vid.translate_segments(
                [{"start": 0.0, "end": 1.0, "text": "   \n "}],
                translator=FakeTranslator(),
                retry_delay=0.0,
            )

    def test_newline_in_translation_is_normalized(self):
        segments = [{"start": 0.0, "end": 1.0, "text": "第一句"}]
        fake = FakeTranslator({"第一句": "Câu một\nDòng hai"})
        _, records = App_dich_vid.translate_segments(
            segments, translator=fake, retry_delay=0.0, request_delay=0.0
        )
        self.assertEqual(records[0]["translated"], "Câu một Dòng hai")

    def test_untranslated_cjk_response_raises_error_instead_of_marking_ok(self):
        segments = [{"start": 0.0, "end": 1.0, "text": "你好世界"}]
        fake = FakeTranslator({"你好世界": "你好世界"})
        with self.assertRaises(RuntimeError):
            App_dich_vid.translate_segments(
                segments, translator=fake, max_retries=2, retry_delay=0.0, request_delay=0.0
            )

    def test_gtx_fallback_handles_invalid_payload_and_timeout(self):
        class BadResp:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return b'{"unexpected": true}'

        with patch.object(App_dich_vid.urllib.request, "urlopen", return_value=BadResp()):
            with self.assertRaises(ValueError):
                App_dich_vid._translate_via_google_gtx("你好")

        with patch.object(App_dich_vid.urllib.request, "urlopen", side_effect=TimeoutError("timed out")):
            with self.assertRaises(TimeoutError):
                App_dich_vid._translate_via_google_gtx("你好")


class TestStatePersistenceAndRecovery(unittest.TestCase):
    def test_save_and_load_state_after_mid_process_stop_and_resume_translation(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_path = os.path.join(tmp, "state.json")
            segments = [
                {"start": 0.0, "end": 1.0, "text": "第一句"},
                {"start": 1.0, "end": 2.0, "text": "第二句"},
            ]
            state = pipeline_state.create_initial_state("video.mp4", tmp, segments)
            state["segments"][0]["translated"] = "Câu một"
            state["segments"][0]["translate_status"] = "ok"
            pipeline_state.save_state(state, state_path)

            loaded = pipeline_state.load_state(state_path)
            self.assertIsNotNone(loaded)
            fake = FakeTranslator({"第二句": "Câu hai"})
            App_dich_vid.translate_state_segments(
                loaded, translator=fake, retry_delay=0.0, request_delay=0.0
            )
            # Câu 1 đã ok nên không gọi dịch lại
            self.assertEqual(fake.calls, ["第二句"])
            self.assertEqual(loaded["segments"][0]["translated"], "Câu một")
            self.assertEqual(loaded["segments"][1]["translated"], "Câu hai")

    def test_selective_whisper_retry_preserves_timestamps_and_order(self):
        segments = [
            {"start": 0.5, "end": 2.0, "text": "清楚", "avg_logprob": -0.3},
            {"start": 2.5, "end": 4.0, "text": "模糊", "avg_logprob": -1.5},
        ]
        state = pipeline_state.create_initial_state("dummy.mp4", ".", segments)
        self.assertFalse(state["segments"][0]["needs_review"])
        self.assertTrue(state["segments"][1]["needs_review"])

        fake_model = MagicMock()
        fake_model.transcribe.return_value = {
            "segments": [{"start": 0.2, "end": 1.4, "text": "清晰结果", "avg_logprob": -0.4}]
        }
        with patch.object(App_dich_vid.whisper, "load_audio", return_value=[0.0] * (16000 * 6)):
            improved = App_dich_vid.retry_uncertain_segments("dummy.mp4", fake_model, state)

        self.assertEqual(improved, 1)
        self.assertEqual(state["segments"][1]["origin"], "清晰结果")
        self.assertEqual(state["segments"][1]["stt_status"], "retried_ok")
        # Timestamp gốc vẫn được bảo toàn
        self.assertEqual(state["segments"][1]["start"], 2.5)
        self.assertEqual(state["segments"][1]["end"], 4.0)


class TestSRTAndTimeline(unittest.TestCase):
    def test_format_srt_timestamp(self):
        self.assertEqual(ghepvid.format_srt_timestamp(0), "00:00:00,000")
        self.assertEqual(ghepvid.format_srt_timestamp(65.432), "00:01:05,432")
        self.assertEqual(ghepvid.format_srt_timestamp(3661.005), "01:01:01,005")

    def test_write_srt_utf8_with_vietnamese_path_and_multi_dot(self):
        segments = [
            {"start": 0.5, "end": 2.0, "text": "A"},
            {"start": 1.8, "end": 3.5, "text": "B"},
        ]
        texts = ["Xin chào các bạn", "Chúc một ngày tốt lành"]
        with tempfile.TemporaryDirectory() as tmp:
            sub_dir = os.path.join(tmp, "thư mục tiếng việt")
            srt_path = os.path.join(sub_dir, "DICH_video.test.v2.srt")
            ghepvid.write_srt_file(segments, texts, srt_path)
            self.assertTrue(os.path.exists(srt_path))
            with open(srt_path, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertIn("1\n00:00:00,500 --> 00:00:02,000\nXin chào các bạn", content)
            self.assertIn("2\n00:00:02,000 --> 00:00:03,500\nChúc một ngày tốt lành", content)

    def test_dynamic_timeline_prevents_overlap(self):
        segments = [
            {"start": 0.5, "end": 1.5},
            {"start": 1.8, "end": 2.5},
            {"start": 10.0, "end": 11.0},
        ]
        durations = [2.0, 1.0, None]
        timeline = ghepvid.compute_dynamic_timeline(segments, durations, pause_seconds=0.2)
        self.assertAlmostEqual(timeline[0], 0.5)
        self.assertAlmostEqual(timeline[1], 2.7)
        self.assertIsNone(timeline[2])


class TestMP3ValidationAndRecovery(unittest.TestCase):
    def test_validate_mp3_rejects_empty_and_corrupt_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty_mp3 = os.path.join(tmp, "empty.mp3")
            with open(empty_mp3, "wb") as f:
                f.write(b"")
            ok, _, err = voice.validate_mp3_file(empty_mp3)
            self.assertFalse(ok)
            self.assertIn("rỗng", err)

            corrupt_mp3 = os.path.join(tmp, "corrupt.mp3")
            with open(corrupt_mp3, "wb") as f:
                f.write(b"NOT_AN_MP3_STREAM")

            class CorruptClip:
                def __init__(self, path):
                    raise OSError("Cannot decode stream")

            ok2, _, err2 = voice.validate_mp3_file(corrupt_mp3, audio_clip_cls=CorruptClip)
            self.assertFalse(ok2)
            self.assertIn("Không giải mã được", err2)

    def test_tts_middle_failure_marks_failed_and_rerun_only_retries_failed_segment(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = os.path.join(tmp, "voiceover_pro")
            segments = [
                {"start": 0.0, "end": 1.0, "text": "一"},
                {"start": 1.0, "end": 2.0, "text": "二"},
                {"start": 2.0, "end": 3.0, "text": "三"},
            ]
            state = pipeline_state.create_initial_state("v.mp4", tmp, segments)
            for idx, txt in enumerate(["Một", "Hai", "Ba"]):
                state["segments"][idx]["translated"] = txt
                state["segments"][idx]["translate_status"] = "ok"

            synth_calls = []

            class FakeCommunicateFailMiddle:
                def __init__(self, text, v, rate="+20%"):
                    self.text = text

                async def save(self, filename):
                    synth_calls.append(self.text)
                    if self.text == "Hai":
                        raise RuntimeError("Middle TTS fail")
                    with open(filename, "wb") as fp:
                        fp.write(b"VALID_MP3")

            fake_clip_cls = make_valid_clip_factory(1.2)
            with patch.object(voice, "AudioFileClip", fake_clip_cls):
                with patch.object(voice.edge_tts, "Communicate", FakeCommunicateFailMiddle):
                    with patch.object(voice.asyncio, "sleep", new=AsyncMock()):
                        summary1 = voice.run_voice_generation(
                            output_folder=out_dir,
                            max_retries=2,
                            skip_existing=True,
                            state=state,
                        )

            self.assertEqual(summary1["succeeded"], 2)
            self.assertEqual(summary1["failed_indices"], [2])
            self.assertEqual(state["segments"][1]["tts_status"], "failed")
            # Không tạo file 0 byte cho câu lỗi
            self.assertFalse(os.path.exists(os.path.join(out_dir, "ms_cau_2.mp3")))

            # Chạy lại lần 2: chỉ tổng hợp câu 2 bị lỗi, giữ nguyên câu 1 và 3
            synth_calls.clear()

            class FakeCommunicateRecover:
                def __init__(self, text, v, rate="+20%"):
                    self.text = text

                async def save(self, filename):
                    synth_calls.append(self.text)
                    with open(filename, "wb") as fp:
                        fp.write(b"RECOVERED_MP3")

            with patch.object(voice, "AudioFileClip", fake_clip_cls):
                with patch.object(voice.edge_tts, "Communicate", FakeCommunicateRecover):
                    summary2 = voice.run_voice_generation(
                        output_folder=out_dir,
                        max_retries=2,
                        skip_existing=True,
                        state=state,
                    )

            self.assertEqual(synth_calls, ["Hai"])
            self.assertEqual(summary2["succeeded"], 3)
            self.assertEqual(summary2["skipped_existing"], 2)
            self.assertEqual(summary2["failed_indices"], [])

    def test_auto_voice_over_blocks_export_when_audio_missing_unless_confirmed(self):
        with tempfile.TemporaryDirectory() as tmp:
            video_path = os.path.join(tmp, "clip.sample.v1.mp4")
            with open(video_path, "wb") as f:
                f.write(b"fake_video")
            audio_dir = os.path.join(tmp, "voiceover_pro")
            os.makedirs(audio_dir, exist_ok=True)
            out_dir = os.path.join(tmp, "KET_QUA")

            with self.assertRaises(ghepvid.MissingAudioError) as ctx:
                ghepvid.auto_voice_over(
                    video_path,
                    segments=[{"start": 0.0, "end": 1.0, "text": "你好"}],
                    audio_folder=audio_dir,
                    output_dir=out_dir,
                    allow_missing_audio=False,
                )
            self.assertEqual(ctx.exception.missing_indices, [1])

            # Khi người dùng chủ động xác nhận allow_missing_audio=True thì mới xuất
            mock_video = MagicMock()
            mock_video.audio = None
            mock_video.duration = 5.0
            mock_video.set_duration.return_value = mock_video
            with patch.object(ghepvid, "VideoFileClip", return_value=mock_video):
                out_path = ghepvid.auto_voice_over(
                    video_path,
                    segments=[{"start": 0.0, "end": 1.0, "text": "你好"}],
                    audio_folder=audio_dir,
                    output_dir=out_dir,
                    allow_missing_audio=True,
                )
            self.assertEqual(os.path.basename(out_path), "DICH_clip.sample.v1.mp4")

    def test_voiceover_longer_than_video_extends_last_frame_without_cutoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            video_path = os.path.join(tmp, "short.mp4")
            with open(video_path, "wb") as f:
                f.write(b"fake_video")
            audio_dir = os.path.join(tmp, "voiceover_pro")
            os.makedirs(audio_dir, exist_ok=True)
            mp3_path = os.path.join(audio_dir, "ms_cau_1.mp3")
            with open(mp3_path, "wb") as f:
                f.write(b"VALID_MP3")
            out_dir = os.path.join(tmp, "KET_QUA")

            fake_clip_cls = make_valid_clip_factory(4.0)
            mock_video = MagicMock()
            mock_video.audio = None
            mock_video.duration = 2.0
            mock_video.get_frame.return_value = "frame"

            mock_extended = MagicMock()
            mock_extended.with_audio.return_value = mock_extended
            mock_extended.set_audio.return_value = mock_extended
            mock_extended.set_duration.return_value = mock_extended

            with patch.object(voice, "AudioFileClip", fake_clip_cls):
                with patch.object(ghepvid, "AudioFileClip", fake_clip_cls):
                    with patch.object(ghepvid, "VideoFileClip", return_value=mock_video):
                        with patch.object(ghepvid, "ImageClip", return_value=MagicMock()):
                            with patch.object(ghepvid, "concatenate_videoclips", return_value=mock_extended):
                                with patch.object(ghepvid, "CompositeAudioClip", return_value=MagicMock()):
                                    ghepvid.auto_voice_over(
                                        video_path,
                                        segments=[{"start": 0.0, "end": 1.5, "text": "你好"}],
                                        audio_folder=audio_dir,
                                        output_dir=out_dir,
                                        allow_timeline_conflicts=True,
                                    )

            mock_extended.set_duration.assert_called_with(4.0)

    def test_intermediate_data_preserved_on_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_path = os.path.join(tmp, "state.json")
            txt_path = os.path.join(tmp, "tiengviet.txt")
            voice_dir = os.path.join(tmp, "voiceover_pro")
            os.makedirs(voice_dir, exist_ok=True)
            mp3_1 = os.path.join(voice_dir, "ms_cau_1.mp3")
            with open(mp3_1, "wb") as f:
                f.write(b"VALID_MP3")
            with open(txt_path, "w", encoding="utf-8") as f:
                f.write("Câu một\nCâu hai\n")

            state = pipeline_state.create_initial_state(
                "video.mp4",
                tmp,
                [{"start": 0.0, "end": 1.0, "text": "一"}, {"start": 1.0, "end": 2.0, "text": "二"}],
            )
            state["segments"][0]["translated"] = "Câu một"
            state["segments"][0]["translate_status"] = "ok"
            state["segments"][0]["tts_status"] = "ok"
            state["segments"][1]["translated"] = "Câu hai"
            state["segments"][1]["translate_status"] = "ok"
            state["segments"][1]["tts_status"] = "failed"
            pipeline_state.save_state(state, state_path)

            # Giả lập xuất video bị chặn do câu 2 chưa có MP3 -> dữ liệu trung gian vẫn phải còn nguyên
            with self.assertRaises(ghepvid.MissingAudioError):
                ghepvid.auto_voice_over(
                    "video.mp4" if os.path.exists("video.mp4") else txt_path,
                    segments=[{"start": 0.0, "end": 1.0, "text": "一"}, {"start": 1.0, "end": 2.0, "text": "二"}],
                    audio_folder=voice_dir,
                    output_dir=tmp,
                    allow_missing_audio=False,
                )

            self.assertTrue(os.path.exists(state_path))
            self.assertTrue(os.path.exists(txt_path))
            self.assertTrue(os.path.exists(mp3_1))
            report = pipeline_state.build_processing_report(state)
            self.assertEqual(report["tts_failed_indices"], [2])
            self.assertEqual(report["tts_succeeded"], 1)

    def test_real_ffmpeg_voiceover_longer_than_video_not_truncated(self):
        repo_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        ffmpeg_exe = os.path.join(repo_dir, "ffmpeg.exe")
        ffprobe_exe = os.path.join(repo_dir, "ffprobe.exe")
        if not (os.path.exists(ffmpeg_exe) and os.path.exists(ffprobe_exe)):
            self.skipTest("Không có ffmpeg.exe/ffprobe.exe tại thư mục gốc")

        with tempfile.TemporaryDirectory() as tmp:
            video_path = os.path.join(tmp, "short_2s.mp4")
            audio_dir = os.path.join(tmp, "voiceover_pro")
            out_dir = os.path.join(tmp, "KET_QUA")
            os.makedirs(audio_dir, exist_ok=True)
            mp3_path = os.path.join(audio_dir, "ms_cau_1.mp3")

            # Tạo video thật 2.0s (không có audio) và MP3 thật 4.0s
            subprocess.run(
                [ffmpeg_exe, "-y", "-f", "lavfi", "-i", "color=c=blue:s=320x240:d=2", "-c:v", "libx264", video_path],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            subprocess.run(
                [ffmpeg_exe, "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=4", "-c:a", "libmp3lame", mp3_path],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )

            out_mp4 = ghepvid.auto_voice_over(
                video_path,
                segments=[{"start": 0.0, "end": 1.5, "text": "你好"}],
                audio_folder=audio_dir,
                output_dir=out_dir,
                allow_timeline_conflicts=True,
            )
            self.assertTrue(os.path.exists(out_mp4))

            probe = subprocess.run(
                [ffprobe_exe, "-v", "error", "-show_entries", "stream=codec_type,codec_name,duration", "-of", "json", out_mp4],
                check=True, capture_output=True, text=True,
            )
            streams = json.loads(probe.stdout)["streams"]
            v_streams = [s for s in streams if s["codec_type"] == "video"]
            a_streams = [s for s in streams if s["codec_type"] == "audio"]
            self.assertEqual(len(v_streams), 1)
            self.assertEqual(len(a_streams), 1)
            self.assertGreaterEqual(float(v_streams[0]["duration"]), 3.9)
            self.assertGreaterEqual(float(a_streams[0]["duration"]), 3.9)


class TestFingerprintTimelineAndSync(unittest.TestCase):
    def test_mp3_regenerated_when_translation_or_rate_changes_fingerprint(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = os.path.join(tmp, "voiceover_pro")
            state = pipeline_state.create_initial_state(
                "v.mp4", tmp, [{"start": 0.0, "end": 2.0, "text": "你好"}]
            )
            state["segments"][0]["translated"] = "Xin chào"
            state["segments"][0]["translate_status"] = "ok"

            calls = []

            class FakeComm:
                def __init__(self, text, v, rate="+20%"):
                    calls.append((text, rate))

                async def save(self, filename):
                    with open(filename, "wb") as fp:
                        fp.write(b"MP3_DATA")

            fake_clip = make_valid_clip_factory(1.0)
            with patch.object(voice, "AudioFileClip", fake_clip):
                with patch.object(voice.edge_tts, "Communicate", FakeComm):
                    s1 = voice.run_voice_generation(output_folder=out_dir, rate_percent=20, state=state)
                    self.assertEqual(s1["skipped_existing"], 0)
                    self.assertEqual(calls, [("Xin chào", "+20%")])

                    # Đổi tốc độ sang +40% -> fingerprint khác -> phải tạo lại MP3
                    s2 = voice.run_voice_generation(output_folder=out_dir, rate_percent=40, state=state)
                    self.assertEqual(s2["skipped_existing"], 0)
                    self.assertEqual(calls[-1], ("Xin chào", "+40%"))

                    # Đổi nội dung dịch -> fingerprint khác -> phải tạo lại MP3
                    state["segments"][0]["translated"] = "Chào bạn"
                    s3 = voice.run_voice_generation(output_folder=out_dir, rate_percent=40, state=state)
                    self.assertEqual(s3["skipped_existing"], 0)
                    self.assertEqual(calls[-1], ("Chào bạn", "+40%"))

    def test_timestamp_change_and_inconsistent_state_invalidated(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = pipeline_state.create_initial_state(
                "v.mp4", tmp, [{"start": 0.0, "end": 2.0, "text": "一"}, {"start": 2.0, "end": 4.0, "text": "二"}]
            )
            for s, txt in zip(state["segments"], ["Một", "Hai"]):
                s["translated"] = txt
                s["translate_status"] = "ok"
                s["tts_status"] = "ok"
                s["tts_fingerprint"] = pipeline_state.compute_tts_fingerprint(txt, voice.DEFAULT_VOICE, 20)

            # Câu 1 bị thay đổi timestamp; câu 2 state báo ok nhưng thiếu file MP3
            state["segments"][0]["end"] = 2.5
            inv = pipeline_state.invalidate_stale_segments(state, voice.DEFAULT_VOICE, 20)
            self.assertIn(1, inv["invalidated_translations"])
            self.assertIn(1, inv["invalidated_tts"])
            self.assertIn(2, inv["invalidated_tts"])
            self.assertEqual(state["segments"][0]["translate_status"], "pending")
            self.assertEqual(state["segments"][1]["tts_status"], "pending")

    def test_manual_tiengviet_edits_preserved_and_invalidate_only_edited_tts(self):
        with tempfile.TemporaryDirectory() as tmp:
            txt_path = os.path.join(tmp, "tiengviet.txt")
            with open(txt_path, "w", encoding="utf-8") as f:
                f.write("Một\nHai đã sửa\n")

            state = pipeline_state.create_initial_state(
                "v.mp4", tmp, [{"start": 0.0, "end": 1.0, "text": "一"}, {"start": 1.0, "end": 2.0, "text": "二"}]
            )
            state["segments"][0]["translated"] = "Một"
            state["segments"][0]["translate_status"] = "ok"
            state["segments"][0]["tts_status"] = "ok"
            state["segments"][1]["translated"] = "Hai"
            state["segments"][1]["translate_status"] = "ok"
            state["segments"][1]["tts_status"] = "ok"

            edited = pipeline_state.sync_manual_tiengviet_edits(state, txt_path)
            self.assertEqual(edited, 1)
            self.assertEqual(state["segments"][0]["tts_status"], "ok")
            self.assertEqual(state["segments"][1]["translated"], "Hai đã sửa")
            self.assertEqual(state["segments"][1]["tts_status"], "pending")

    def test_timeline_conflict_and_overlap_detection(self):
        segments = [
            {"start": 0.0, "end": 1.5, "text": "一"},
            {"start": 1.2, "end": 2.5, "text": "二"},  # chồng lấn + bị đẩy trễ bởi câu 1
        ]
        analysis = ghepvid.analyze_timeline_conflicts(segments, [3.0, 1.0], pause_seconds=0.2)
        self.assertTrue(analysis["has_conflicts"])
        self.assertEqual(analysis["entries"][1]["actual_start"], 3.2)
        self.assertTrue(analysis["entries"][1]["overlaps_prev"])
        self.assertAlmostEqual(analysis["entries"][1]["shifted_seconds"], 2.0)

    def test_whisper_retry_invalidates_translation_and_keeps_no_speech_review(self):
        segments = [{"start": 1.0, "end": 3.0, "text": "旧", "avg_logprob": -1.4, "no_speech_prob": 0.75}]
        state = pipeline_state.create_initial_state("dummy.mp4", ".", segments)
        state["segments"][0]["translated"] = "Cũ"
        state["segments"][0]["translate_status"] = "ok"
        state["segments"][0]["tts_status"] = "ok"

        fake_model = MagicMock()
        fake_model.transcribe.return_value = {
            "segments": [{"start": 0.1, "end": 1.5, "text": "新内容", "avg_logprob": -0.4}]
        }
        with patch.object(App_dich_vid.whisper, "load_audio", return_value=[0.0] * (16000 * 5)):
            improved = App_dich_vid.retry_uncertain_segments("dummy.mp4", fake_model, state)

        self.assertEqual(improved, 1)
        self.assertEqual(state["segments"][0]["origin"], "新内容")
        self.assertEqual(state["segments"][0]["translate_status"], "pending")
        self.assertEqual(state["segments"][0]["tts_status"], "pending")
        # Vẫn giữ needs_review vì no_speech_prob=0.75 > 0.6
        self.assertTrue(state["segments"][0]["needs_review"])

    def test_context_translation_rejects_cjk_and_falls_back(self):
        segments = [
            {"start": 0.0, "end": 1.0, "text": "你来了"},
            {"start": 1.0, "end": 1.5, "text": "好"},
            {"start": 1.6, "end": 2.5, "text": "走吧"},
        ]

        class CjkContextTranslator:
            def translate(self, text, src="zh-cn", dest="vi"):
                if "\n" in text:
                    return SimpleNamespace(text="Bạn đến rồi\n好\nĐi thôi")
                return SimpleNamespace(text={"你来了": "Bạn đến rồi", "好": "Được", "走吧": "Đi thôi"}[text])

        _, records = App_dich_vid.translate_segments(
            segments, translator=CjkContextTranslator(), retry_delay=0.0, request_delay=0.0
        )
        self.assertEqual([r["translated"] for r in records], ["Bạn đến rồi", "Được", "Đi thôi"])

    def test_real_ffmpeg_audio_and_synced_srt_integration(self):
        repo_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        ffmpeg_exe = os.path.join(repo_dir, "ffmpeg.exe")
        ffprobe_exe = os.path.join(repo_dir, "ffprobe.exe")
        if not (os.path.exists(ffmpeg_exe) and os.path.exists(ffprobe_exe)):
            self.skipTest("Không có ffmpeg.exe/ffprobe.exe tại thư mục gốc")

        with tempfile.TemporaryDirectory() as tmp:
            video_path = os.path.join(tmp, "sample_6s.mp4")
            audio_dir = os.path.join(tmp, "voiceover_pro")
            out_dir = os.path.join(tmp, "KET_QUA")
            srt_path = os.path.join(out_dir, "DICH_sample_6s.srt")
            os.makedirs(audio_dir, exist_ok=True)

            subprocess.run(
                [ffmpeg_exe, "-y", "-f", "lavfi", "-i", "color=c=black:s=320x240:d=6", "-c:v", "libx264", video_path],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            subprocess.run(
                [ffmpeg_exe, "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=3", "-c:a", "libmp3lame", os.path.join(audio_dir, "ms_cau_1.mp3")],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            subprocess.run(
                [ffmpeg_exe, "-y", "-f", "lavfi", "-i", "sine=frequency=520:duration=1.5", "-c:a", "libmp3lame", os.path.join(audio_dir, "ms_cau_2.mp3")],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )

            segs = [
                {"start": 0.0, "end": 1.5, "text": "一"},
                {"start": 1.8, "end": 3.5, "text": "二"},
            ]
            # Với allow_timeline_conflicts=False phải chặn và báo xung đột
            with self.assertRaises(ghepvid.TimelineConflictError):
                ghepvid.auto_voice_over(
                    video_path,
                    segments=segs,
                    audio_folder=audio_dir,
                    output_dir=out_dir,
                    allow_timeline_conflicts=False,
                )

            # Với allow_timeline_conflicts=True & sync_srt_to_voice=True -> SRT khớp timeline thực tế
            out_mp4 = ghepvid.auto_voice_over(
                video_path,
                segments=segs,
                audio_folder=audio_dir,
                output_dir=out_dir,
                allow_timeline_conflicts=True,
                srt_output_path=srt_path,
                translated_texts=["Câu một", "Câu hai"],
                sync_srt_to_voice=True,
            )
            self.assertTrue(os.path.exists(out_mp4))
            self.assertTrue(os.path.exists(srt_path))
            with open(srt_path, "r", encoding="utf-8") as f:
                srt_content = f.read()
            # Câu 2 bị đẩy sang >= 3.2s do câu 1 dài ~3.05s + 0.2s nghỉ
            self.assertIn("00:00:03,", srt_content)


if __name__ == "__main__":
    unittest.main()
