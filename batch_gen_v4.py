#!/usr/bin/env python3
"""批量漫剧生成 v4 — 修复音频输出"""
import json, uuid, urllib.request, urllib.parse, sys, io, time, shutil, subprocess
from pathlib import Path
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

COMFY_URL = "http://127.0.0.1:8188"
INPUT_DIR = Path(r"F:\ComfyUI-aki\ComfyUI\input")
FFMPEG = r"F:\ComfyUI-aki\.ext\Library\bin\ffmpeg.exe"

def submit(prompt_data):
    client_id = str(uuid.uuid4())
    body = json.dumps({"prompt": prompt_data, "client_id": client_id}).encode("utf-8")
    req = urllib.request.Request(f"{COMFY_URL}/prompt", data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as resp:
            result = json.loads(resp.read())
    except urllib.error.HTTPError as e:
        err = e.read().decode()
        raise RuntimeError(f"API Error {e.code}: {err[:300]}")
    errors = result.get("node_errors", {})
    if errors:
        raise RuntimeError(f"Node errors: {json.dumps(errors, indent=2)[:500]}")
    pid = result.get("prompt_id")
    if not pid:
        raise RuntimeError("Submit failed")
    return pid

def wait_for_output(pid):
    start = time.time()
    max_wait = 600
    while time.time() - start < max_wait:
        time.sleep(3)
        try:
            with urllib.request.urlopen(f"{COMFY_URL}/history/{pid}") as resp:
                h = json.loads(resp.read())
            if pid in h:
                s = h[pid].get("status", {})
                if s.get("status_str") == "error":
                    raise RuntimeError(f"Gen error: {s}")
                for nid, nout in h[pid].get("outputs", {}).items():
                    for key in ("images", "gifs"):
                        files = nout.get(key, [])
                        if files:
                            return files[0]
        except urllib.error.HTTPError:
            pass
    raise TimeoutError(f"Timeout after {max_wait}s")

def download(img_info, out_path):
    fn = img_info["filename"]
    sf = img_info.get("subfolder", "")
    tp = img_info.get("type", "output")
    params = urllib.parse.urlencode({"filename": fn, "subfolder": sf, "type": tp})
    urllib.request.urlretrieve(f"{COMFY_URL}/view?{params}", out_path)

# ========== T2I ==========
def run_t2i(t2i_prompt, neg_prompt, seed):
    p = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "z_image_turbo_bf16.safetensors", "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen_3_4b.safetensors", "type": "lumina2", "device": "default"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": "ae.safetensors"}},
        "4": {"class_type": "EmptySD3LatentImage", "inputs": {"width": 1920, "height": 1088, "batch_size": 1}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": t2i_prompt}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": neg_prompt}},
        "7": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["1", 0], "shift": 3.0}},
        "8": {"class_type": "KSampler", "inputs": {"model": ["7", 0], "positive": ["5", 0], "negative": ["6", 0], "latent_image": ["4", 0], "seed": seed, "steps": 6, "cfg": 1.0, "sampler_name": "dpmpp_2m_sde_gpu", "scheduler": "simple", "denoise": 1.0}},
        "9": {"class_type": "VAEDecode", "inputs": {"samples": ["8", 0], "vae": ["3", 0]}},
        "10": {"class_type": "SaveImage", "inputs": {"images": ["9", 0], "filename_prefix": "_t2i"}},
    }
    return submit(p)

# ========== I2V (带音频) ==========
def run_i2v(image_file, i2v_prompt, neg_prompt, seed, frames=97, fps=24):
    af = int(frames * 25 / fps)
    p = {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "ltx-2.3-22b-distilled-fp8.safetensors"}},
        "2": {"class_type": "LTXAVTextEncoderLoader", "inputs": {"text_encoder": "gemma_3_12B_it_fp4_mixed.safetensors", "ckpt_name": "ltx-2.3-22b-distilled-fp8.safetensors", "device": "default"}},
        "3": {"class_type": "LTXVAudioVAELoader", "inputs": {"ckpt_name": "ltx-2.3-22b-distilled-fp8.safetensors"}},
        "4": {"class_type": "LoadImage", "inputs": {"image": image_file}},
        "5": {"class_type": "LTXVPreprocess", "inputs": {"image": ["4", 0], "img_compression": 18}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": i2v_prompt}},
        "7": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": neg_prompt}},
        "8": {"class_type": "LTXVConditioning", "inputs": {"positive": ["6", 0], "negative": ["7", 0], "frame_rate": float(fps)}},
        "9": {"class_type": "EmptyLTXVLatentVideo", "inputs": {"width": 1280, "height": 720, "length": frames, "batch_size": 1}},
        "10": {"class_type": "LTXVImgToVideoConditionOnly", "inputs": {"vae": ["1", 2], "image": ["5", 0], "latent": ["9", 0], "strength": 0.7, "bypass": False}},
        "11": {"class_type": "LTXVEmptyLatentAudio", "inputs": {"audio_vae": ["3", 0], "frames_number": af, "frame_rate": 25, "batch_size": 1}},
        "12": {"class_type": "LTXVConcatAVLatent", "inputs": {"video_latent": ["10", 0], "audio_latent": ["11", 0]}},
        "13": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler"}},
        "14": {"class_type": "CFGGuider", "inputs": {"model": ["1", 0], "positive": ["8", 0], "negative": ["8", 1], "cfg": 1.0}},
        "15": {"class_type": "RandomNoise", "inputs": {"noise_seed": seed}},
        "16": {"class_type": "ManualSigmas", "inputs": {"sigmas": "1.0, 0.99375, 0.9875, 0.98125, 0.975, 0.909375, 0.725, 0.421875, 0.0"}},
        "17": {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": ["15", 0], "guider": ["14", 0], "sampler": ["13", 0], "sigmas": ["16", 0], "latent_image": ["12", 0]}},
        "18": {"class_type": "LTXVSeparateAVLatent", "inputs": {"av_latent": ["17", 0]}},
        "19": {"class_type": "LTXVTiledVAEDecode", "inputs": {"latents": ["18", 0], "vae": ["1", 2], "horizontal_tiles": 2, "vertical_tiles": 2, "overlap": 2, "last_frame_fix": False}},
        "20": {"class_type": "VHS_VideoCombine", "inputs": {"images": ["19", 0], "audio": ["21", 0], "frame_rate": float(fps), "loop_count": 0, "filename_prefix": "_i2v", "format": "video/h264-mp4", "pingpong": False, "save_output": True}},
        "21": {"class_type": "LTXVAudioVAEDecode", "inputs": {"samples": ["18", 1], "audio_vae": ["3", 0]}},
    }
    return submit(p)

# ========== 主流程 ==========
if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="批量漫剧生成 v4 — 带音频")
    parser.add_argument("config", help="JSON 配置文件")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    with open(args.config, 'r', encoding='utf-8') as f:
        config = json.load(f)

    out_dir = Path(config.get("output_dir", "output"))
    out_dir.mkdir(parents=True, exist_ok=True)
    default_neg = config.get("neg_prompt", "low quality...")
    char_desc = config.get("character_desc", "")
    shots = config["shots"]

    total_start = time.time()
    print(f"=== 批量漫剧生成 v4 (带音频) ===")
    print(f"输出: {out_dir.resolve()}")
    print(f"镜次: {len(shots)}")
    if char_desc: print(f"角色: {char_desc[:60]}...")

    stats = {"ok": 0, "fail": 0}

    if args.dry_run:
        for s in shots:
            sn = s.get("scene","?")
            f = s.get("frames", 97)
            print(f"  [{sn}] {f}f ({f/24:.1f}s) {s['t2i_prompt'][:50]}...")
        exit(0)

    # ═══ 阶段一：批量 T2I ═══
    phase_start = time.time()
    print(f"\n{'═'*40}\n阶段一：批量文生图\n{'═'*40}")

    def build_prompt(base, char_desc):
        if char_desc and char_desc not in base:
            return f"{char_desc}, {base}"
        return base

    t2i_jobs = []
    for idx, shot in enumerate(shots, 1):
        scene = shot.get("scene", f"shot{idx:03d}")
        seed = shot.get("seed", idx * 100)
        prompt = build_prompt(shot["t2i_prompt"], char_desc)
        print(f"  [{idx}] {scene} T2I...", end=" ", flush=True)
        try:
            pid = run_t2i(prompt, shot.get("neg_prompt", default_neg), seed)
            t2i_jobs.append((idx, scene, pid))
            print("submitted")
        except Exception as e:
            print(f"FAIL: {e}")

    generated = {}
    for idx, scene, pid in t2i_jobs:
        try:
            info = wait_for_output(pid)
            img_path = out_dir / f"{scene}.png"
            download(info, img_path)
            shutil.copy(img_path, INPUT_DIR / info["filename"])
            generated[scene] = info["filename"]
            print(f"  ✓ {scene}")
            stats["ok"] += 1
        except Exception as e:
            print(f"  ✗ {scene}: {e}")
            stats["fail"] += 1

    print(f"  图片就绪 ({time.time()-phase_start:.0f}s)")

    # ═══ 阶段二：批量 I2V ═══
    phase_start = time.time()
    print(f"\n{'═'*40}\n阶段二：批量图生视频 (带音频)\n{'═'*40}")

    i2v_jobs = []
    for idx, shot in enumerate(shots, 1):
        scene = shot.get("scene", f"shot{idx:03d}")
        if scene not in generated: continue
        frames = shot.get("frames", 97)
        fps = shot.get("fps", 24)
        seed = shot.get("seed", idx * 100)
        i2v_p = build_prompt(shot["i2v_prompt"], char_desc)
        print(f"  [{idx}] {scene} I2V ({frames}f)...", end=" ", flush=True)
        try:
            pid = run_i2v(generated[scene], i2v_p, shot.get("neg_prompt", default_neg), seed + 1, frames, fps)
            i2v_jobs.append((scene, pid))
            print("submitted")
        except Exception as e:
            print(f"FAIL: {e}")

    for scene, pid in i2v_jobs:
        try:
            info = wait_for_output(pid)
            vid_path = out_dir / f"{scene}.mp4"
            download(info, vid_path)
            fn = generated.get(scene, "")
            if fn: (INPUT_DIR / fn).unlink(missing_ok=True)
            print(f"  ✓ {scene}")
        except Exception as e:
            print(f"  ✗ {scene}: {e}")

    print(f"  视频就绪 ({time.time()-phase_start:.0f}s)")

    # ═══ 阶段三：合并 ═══
    merge_name = config.get("merge_output", "")
    if merge_name and stats["ok"] > 1:
        vid_list = []
        for s in shots:
            vp = out_dir / f"{s.get('scene','?')}.mp4"
            if vp.exists(): vid_list.append(str(vp.resolve()))
        if len(vid_list) > 1:
            print(f"\n{'═'*40}\n合并 {len(vid_list)} 个视频 → {merge_name}\n{'═'*40}")
            lf = out_dir / "_concat.txt"
            with open(lf, "w", encoding="utf-8") as f:
                for v in vid_list: f.write(f"file '{v}'\n")
            try:
                subprocess.run([FFMPEG, "-f", "concat", "-safe", "0", "-i", str(lf), "-c", "copy", str(out_dir / merge_name), "-y"],
                             check=True, capture_output=True, text=True)
                print(f"  ✓ {merge_name}")
                lf.unlink()
            except subprocess.CalledProcessError as e:
                print(f"  ✗ 合并失败: {e.stderr[:200]}")

    total = time.time() - total_start
    print(f"\n{'═'*40}\n完成！{stats['ok']}/{len(shots)} OK, {stats['fail']} FAIL")
    print(f"  实际耗时: {total:.0f}s ({total/60:.1f}min)")
