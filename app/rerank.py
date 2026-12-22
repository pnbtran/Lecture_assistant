"""
rerank.py — reranker cross-encoder cục bộ, TUỲ CHỌN và TẮT mặc định (v2.14).

Không tải model, không gọi mạng, không cài thư viện. Chỉ dùng khi bạn tự đặt model đã duyệt vào một thư mục cục bộ:
    $env:RAG_RERANK_DIR = "D:\\research_assistant\\models\\bge-reranker-v2-m3-onnx"   (chứa model.onnx + tokenizer.json)
    $env:RAG_RETRIEVAL_PRESET = "rerank"
Cần `onnxruntime` và `tokenizers` — hai gói này đã có sẵn trong requirements-lock (phụ thuộc của faster-whisper);
nếu thiếu, reranker tự tắt và báo lý do, việc tìm kiếm vẫn chạy như baseline.

Đánh giá trước khi bật (AGENTS.md mục 18): nguồn, giấy phép, hash của model; đo RAM/độ trễ bằng `eval.py ablate`.
bge-reranker-v2-m3 (theo thông tin công bố, CHƯA đo trên máy này): ~568 triệu tham số, ONNX fp32 ~2,2 GB.
"""
from __future__ import annotations

import os
from pathlib import Path

MAX_LEN = 512
_CACHE: dict[str, object] = {}


class Unavailable(RuntimeError):
    pass


class OnnxReranker:
    """Cross-encoder ONNX chạy CPU. Đầu vào (câu hỏi, đoạn) -> điểm liên quan (logit)."""

    def __init__(self, model_dir: Path, threads: int = 4):
        mdir = Path(model_dir)
        model_p, tok_p = mdir / "model.onnx", mdir / "tokenizer.json"
        if not model_p.is_file() or not tok_p.is_file():
            raise Unavailable(f"thiếu model.onnx hoặc tokenizer.json trong thư mục reranker")
        try:
            import onnxruntime as ort
            from tokenizers import Tokenizer
        except ImportError as e:
            raise Unavailable(f"thiếu thư viện {e.name} (không tự cài)") from None
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = threads
        self.sess = ort.InferenceSession(str(model_p), sess_options=opts, providers=["CPUExecutionProvider"])
        self.tok = Tokenizer.from_file(str(tok_p))
        self.tok.enable_truncation(MAX_LEN)
        self.tok.enable_padding()
        self.inputs = {i.name for i in self.sess.get_inputs()}

    def score(self, query: str, passages: list[str], batch: int = 8) -> list[float]:
        import numpy as np
        out: list[float] = []
        for b in range(0, len(passages), batch):
            enc = self.tok.encode_batch([(query, p) for p in passages[b:b + batch]])
            feed = {"input_ids": np.array([e.ids for e in enc], dtype=np.int64),
                    "attention_mask": np.array([e.attention_mask for e in enc], dtype=np.int64)}
            if "token_type_ids" in self.inputs:
                feed["token_type_ids"] = np.array([e.type_ids for e in enc], dtype=np.int64)
            logits = self.sess.run(None, {k: v for k, v in feed.items() if k in self.inputs})[0]
            out.extend(float(x) for x in np.asarray(logits).reshape(len(enc), -1)[:, 0])
        return out


def load(kind: str):
    """Trả (reranker, lý_do). reranker = None khi tắt hoặc không dùng được — không bao giờ ném lỗi ra ngoài."""
    if not kind:
        return None, "tắt"
    if kind != "onnx":
        return None, f"kiểu reranker không hỗ trợ: {kind}"
    d = os.environ.get("RAG_RERANK_DIR", "").strip()
    if not d:
        return None, "chưa đặt RAG_RERANK_DIR (không tự tải model)"
    if d in _CACHE:
        return _CACHE[d], "ok"
    try:
        r = OnnxReranker(Path(d))
    except Unavailable as e:
        return None, str(e)
    except Exception as e:                       # model hỏng / sai định dạng: tắt, không làm hỏng tìm kiếm
        return None, f"không nạp được reranker ({type(e).__name__})"
    _CACHE[d] = r
    return r, "ok"
