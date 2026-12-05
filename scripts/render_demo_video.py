"""Synthesize 1-5 min 1080p narrated demo video from real OpenMinion run artifacts."""

from __future__ import annotations

import asyncio
import re
import subprocess
from pathlib import Path

import edge_tts
import imageio_ffmpeg

from video_slides import build_scenes, render_frame

VOICE = "en-US-AndrewNeural"


def _probe_duration(ffmpeg_exe: str, audio_path: Path) -> float:
    proc = subprocess.run(
        [ffmpeg_exe, "-i", str(audio_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", proc.stderr)
    if not m:
        return 13.0
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


async def _tts(text: str, out_mp3: Path) -> None:
    comm = edge_tts.Communicate(text, VOICE, rate="-4%")
    await comm.save(str(out_mp3))


async def build_demo_video(project_root: Path) -> Path:
    run_json = project_root / "artifacts" / "latest_sentinel_run.json"
    out_dir = project_root / "demo_Recording"
    tmp_dir = out_dir / "_build_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()

    scenes = build_scenes(run_json)
    segment_mp4s: list[Path] = []
    total_sec = 0.0

    for idx, scene in enumerate(scenes):
        mp3_path = tmp_dir / f"scene_{idx:02d}.mp3"
        await _tts(scene["narration"], mp3_path)
        dur = _probe_duration(ffmpeg_exe, mp3_path) + 0.8
        total_sec += dur

        n_steps = len(scene["lines"])
        step_dur = dur / max(n_steps, 1)
        concat_img_txt = tmp_dir / f"frames_{idx:02d}.txt"
        lines_cfg: list[str] = []
        for s_i in range(1, n_steps + 1):
            png_path = tmp_dir / f"scene_{idx:02d}_step_{s_i:02d}.png"
            render_frame(scene, visible_lines=s_i).save(png_path)
            lines_cfg.append(f"file '{png_path.as_posix()}'")
            lines_cfg.append(f"duration {step_dur:.3f}")
        lines_cfg.append(f"file '{(tmp_dir / f'scene_{idx:02d}_step_{n_steps:02d}.png').as_posix()}'")
        concat_img_txt.write_text("\n".join(lines_cfg) + "\n", encoding="utf-8")

        seg_mp4 = tmp_dir / f"seg_{idx:02d}.mp4"
        subprocess.run(
            [
                ffmpeg_exe,
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_img_txt),
                "-i",
                str(mp3_path),
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-r",
                "12",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-shortest",
                str(seg_mp4),
            ],
            check=True,
            capture_output=True,
        )
        segment_mp4s.append(seg_mp4)

    all_list = tmp_dir / "all_segments.txt"
    all_list.write_text(
        "\n".join(f"file '{p.as_posix()}'" for p in segment_mp4s) + "\n",
        encoding="utf-8",
    )
    final_mp4 = out_dir / "cortensor_sentinel_demo.mp4"
    subprocess.run(
        [
            ffmpeg_exe,
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(all_list),
            "-c",
            "copy",
            str(final_mp4),
        ],
        check=True,
        capture_output=True,
    )
    print(f"VIDEO_READY={final_mp4} TOTAL_DURATION_SEC={total_sec:.1f}")
    return final_mp4


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    asyncio.run(build_demo_video(root))
