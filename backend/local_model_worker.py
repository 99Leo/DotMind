"""Download and run a curated local model inside the project's isolated runtime."""

import json
import os
import sys
from contextlib import nullcontext
from pathlib import Path

from download_progress import DownloadProgress, observe_hub_downloads
from model_catalog import MODEL_FILES, is_model_file, weight_files
from prompt_design import local_branches


MODEL_PATTERNS = [*sorted(MODEL_FILES), "model-*-of-*.safetensors"]


def download(repo_id, directory, force=False, progress_path=None, job_id=None):
    from huggingface_hub import HfApi, file_download, snapshot_download
    from safetensors import safe_open
    from transformers import AutoConfig, AutoTokenizer

    files, revision = {}, None
    patterns = MODEL_PATTERNS
    if progress_path:
        try:
            info = HfApi(token=False).model_info(repo_id, files_metadata=True, timeout=15)
            siblings = info.siblings or []
            files = {item.rfilename: item.size for item in siblings if is_model_file(item.rfilename)}
            revision = info.sha
            if files:
                patterns = list(files)
        except Exception:
            # Progress metadata is optional; the normal download can still proceed.
            pass
    progress = DownloadProgress(directory, progress_path, job_id, files, force) if progress_path else None
    if progress:
        progress.start()
    try:
        with observe_hub_downloads(file_download, progress) if progress else nullcontext():
            snapshot_download(repo_id=repo_id, revision=revision, local_dir=directory, token=False,
                              force_download=force, allow_patterns=patterns)
        if progress:
            progress.set_phase("verify")
        config = AutoConfig.from_pretrained(directory, local_files_only=True, trust_remote_code=False)
        if config.model_type not in ("llama", "lfm2"):
            raise RuntimeError("模型架构与所选版本不匹配。")
        tokenizer = AutoTokenizer.from_pretrained(directory, local_files_only=True, trust_remote_code=False)
        # Exercise each repository's Jinja template before marking it ready.
        prompt_token_ids(tokenizer, [{"role": "system", "content": "请回答问题。"},
                                     {"role": "user", "content": "你好"}])
        # Read the tensor headers without allocating the model or loading its weights into RAM.
        for name in weight_files(Path(directory)):
            with safe_open(str(Path(directory) / name), framework="pt", device="cpu") as shard:
                if not shard.keys():
                    raise RuntimeError("模型权重为空。")
    finally:
        if progress:
            progress.close()


def select_device(torch, required_vram_mb):
    device = "cpu"
    if torch.cuda.is_available():
        most_free = 0
        for index in range(torch.cuda.device_count()):
            try:
                free_bytes, _total_bytes = torch.cuda.mem_get_info(index)
                if free_bytes >= required_vram_mb * 1024 * 1024 and free_bytes > most_free:
                    device = f"cuda:{index}"
                    most_free = free_bytes
            except (RuntimeError, AttributeError):
                continue
    elif getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        device = "mps"
    return device


def prompt_token_ids(tokenizer, messages, limit=2048):
    prompt = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True, enable_thinking=False)
    tokens = tokenizer(prompt, add_special_tokens=False)["input_ids"]
    if len(tokens) <= limit:
        return tokens
    marker = "__SPARK_MIND_USER_BODY__"
    template = tokenizer.apply_chat_template(
        [messages[0], {"role": "user", "content": marker}], tokenize=False,
        add_generation_prompt=True, enable_thinking=False,
    )
    if marker not in template:
        return tokens[-limit:]
    header = template.split(marker, 1)[0]
    prefix = tokenizer(header, add_special_tokens=False)["input_ids"]
    if len(prefix) > limit // 2:
        # Preserve both the beginning of the system prompt and the user role header.
        prefix = prefix[:limit // 4] + prefix[-limit // 4:]
    return prefix + tokens[-(limit - len(prefix)):]


def sampling_options(model_type, model_id):
    if model_type == "lfm2":
        return {"temperature": 0.1, "top_k": 50, "repetition_penalty": 1.05}
    return {"temperature": 1.0 if model_id == "minicpm5-2b" else 0.7, "top_p": 0.95}


def generate_branches(generate, options):
    content = generate(do_sample=True, **options)
    if content.startswith(("[", "{", "```json")):
        return content
    count = len(local_branches(content))
    if count < 3:
        # Retry a sparse or malformed list once, without loading the model again.
        retry = generate(do_sample=False, repetition_penalty=1.05)
        if len(local_branches(retry)) > count:
            return retry
    return content


def infer(directory, required_vram_mb, messages):
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer, logging

    logging.set_verbosity_error()
    tokenizer = AutoTokenizer.from_pretrained(directory, local_files_only=True, trust_remote_code=False)
    device = select_device(torch, required_vram_mb)

    def load(target):
        dtype = torch.float32 if target == "cpu" else torch.float16
        model = AutoModelForCausalLM.from_pretrained(
            directory, dtype=dtype, local_files_only=True, trust_remote_code=False,
        )
        return model.to(target).eval()

    try:
        model = load(device)
    except (RuntimeError, MemoryError):
        if device == "cpu":
            raise
        if device.startswith("cuda"):
            torch.cuda.empty_cache()
        device = "cpu"
        model = load(device)

    token_ids = prompt_token_ids(tokenizer, messages)
    input_ids = torch.tensor([token_ids], dtype=torch.long, device=device)
    def generate(**options):
        result = model.generate(
            input_ids=input_ids, attention_mask=torch.ones_like(input_ids),
            max_new_tokens=256, **options,
        )
        return tokenizer.decode(result[0][input_ids.shape[1]:], skip_special_tokens=True).strip()

    with torch.inference_mode():
        content = generate_branches(generate, sampling_options(model.config.model_type, Path(directory).name))
    label = torch.cuda.get_device_name(int(device.split(":")[1])) if device.startswith("cuda:") else ("Apple GPU" if device == "mps" else "CPU")
    return {"content": content, "device": label}


def main():
    operation = sys.argv[1]
    if operation == "download":
        args = sys.argv[4:]
        progress_path = args[args.index("--progress-file") + 1] if "--progress-file" in args else None
        job_id = args[args.index("--job-id") + 1] if "--job-id" in args else None
        download(sys.argv[2], sys.argv[3], force="--force" in args, progress_path=progress_path, job_id=job_id)
        print(json.dumps({"ok": True}))
    elif operation == "infer":
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        request = json.load(sys.stdin)
        print(json.dumps(infer(sys.argv[2], int(sys.argv[3]), request["messages"]), ensure_ascii=False))
    else:
        raise ValueError("不支持的操作。")


if __name__ == "__main__":
    main()
