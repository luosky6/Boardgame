"""向量模型适配器：文字 → 512 维单位向量（ADR 0013）。

- onnx：本机 CPU 运行 bge-small-zh-v1.5，目录由 RULES_EMBED_MODEL_DIR 指定
  （放 model.onnx、tokenizer.json）。
- 没有配置或文件缺失时返回 None，检索退回关键词，不影响其他功能。
- mock：按二字片段生成固定向量，只用于测试。
"""

import hashlib
import logging
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from app.core.config import get_settings

log = logging.getLogger(__name__)

DIM = 512
QUERY_PREFIX = "为这个句子生成表示以用于检索相关文章："


class TextEmbedder(Protocol):
    name: str

    def documents(self, texts: Sequence[str]) -> np.ndarray: ...

    def query(self, text: str) -> np.ndarray: ...


class OnnxEmbedder:
    name = "bge-small-zh-v1.5"

    def __init__(self, directory: Path) -> None:
        import onnxruntime
        from tokenizers import Tokenizer

        self._tok = Tokenizer.from_file(str(directory / "tokenizer.json"))
        self._tok.enable_truncation(512)
        self._tok.enable_padding()
        self._sess = onnxruntime.InferenceSession(
            str(directory / "model.onnx"), providers=["CPUExecutionProvider"]
        )
        self._inputs = [i.name for i in self._sess.get_inputs()]

    def documents(self, texts: Sequence[str]) -> np.ndarray:
        out = []
        for i in range(0, len(texts), 8):  # 批次小一些，减少内存峰值
            enc = self._tok.encode_batch(list(texts[i : i + 8]))
            ids = np.array([e.ids for e in enc])
            feed: dict[str, Any] = {
                "input_ids": ids,
                "attention_mask": np.array([e.attention_mask for e in enc]),
                "token_type_ids": np.zeros_like(ids),
            }
            hidden: Any = self._sess.run(None, {k: feed[k] for k in self._inputs})[0]
            cls = hidden[:, 0]
            out.append(cls / np.linalg.norm(cls, axis=1, keepdims=True))
        return np.vstack(out).astype(np.float32)

    def query(self, text: str) -> np.ndarray:
        return self.documents([QUERY_PREFIX + text])[0]


class MockEmbedder:
    name = "mock"

    def documents(self, texts: Sequence[str]) -> np.ndarray:
        out = np.full((len(texts), DIM), 1e-6, dtype=np.float32)
        for row, t in enumerate(texts):
            for i in range(len(t) - 1):
                h = hashlib.sha256(t[i : i + 2].encode()).digest()
                out[row, int.from_bytes(h[:4]) % DIM] += 1
        return out / np.linalg.norm(out, axis=1, keepdims=True)

    def query(self, text: str) -> np.ndarray:
        return self.documents([text])[0]


_lock = threading.Lock()
_loaded: tuple[str, TextEmbedder | None] | None = None


def text_embedder() -> TextEmbedder | None:
    """首次使用时载入模型；载入失败只记一次日志。阻塞，应在线程里调用。"""
    global _loaded
    directory = get_settings().rules_embed_model_dir
    with _lock:
        if _loaded is not None and _loaded[0] == directory:
            return _loaded[1]
        found: TextEmbedder | None = None
        if directory == "mock":
            found = MockEmbedder()
        elif directory:
            try:
                found = OnnxEmbedder(Path(directory))
            except Exception as e:  # 缺文件、文件损坏：降级，不能影响其他功能
                log.warning("rules_embedder unavailable error=%s", type(e).__name__)
        _loaded = (directory, found)
        return found
