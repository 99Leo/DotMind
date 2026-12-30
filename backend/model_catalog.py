"""Local model choices and the files shared by download, verification and removal."""

import json
import re


MODELS = {
    "minicpm5-1b": {"name": "MiniCPM5 1B", "repo": "openbmb/MiniCPM5-1B", "sizeGb": 2.17, "vramMb": 3072,
                    "description": "中文导图首选，适合日常扩展主题和整理要点。"},
    "lfm2.5-350m": {"name": "LFM2.5 350M", "repo": "LiquidAI/LFM2.5-350M", "sizeGb": 0.71, "vramMb": 2048,
                    "description": "体积最小，适合用 CPU 尝试简单的关键词联想。"},
    "lfm2.5-1.2b-instruct": {"name": "LFM2.5 1.2B Instruct", "repo": "LiquidAI/LFM2.5-1.2B-Instruct",
                             "sizeGb": 2.35, "vramMb": 4096, "description": "适合多语言导图、提问和按要求生成分支。"},
    "minicpm5-2b": {"name": "MiniCPM5 2B", "repo": "openbmb/MiniCPM5-2B", "sizeGb": 5.04, "vramMb": 7168,
                    "description": "适合梳理较复杂的中文主题，建议在内存充足的电脑上使用。"},
}

REQUIRED_FILES = {"config.json", "generation_config.json", "tokenizer_config.json", "tokenizer.json", "chat_template.jinja"}
MODEL_FILES = REQUIRED_FILES | {"special_tokens_map.json", "model.safetensors", "model.safetensors.index.json", "LICENSE"}


def is_model_file(name):
    return name in MODEL_FILES or bool(re.fullmatch(r"model-\d{5}-of-\d{5}\.safetensors", name))


def weight_files(directory):
    index = directory / "model.safetensors.index.json"
    if not index.is_file():
        return {"model.safetensors"}
    weights = set(json.loads(index.read_bytes())["weight_map"].values())
    if not weights or not all(is_model_file(name) and name.endswith(".safetensors") for name in weights):
        raise ValueError("模型权重索引无效。")
    return weights
