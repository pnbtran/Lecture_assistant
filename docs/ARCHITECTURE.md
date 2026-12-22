# Kiến trúc thực tế — Lecture Assistant (mốc v2.12, cập nhật đến v2.15)

Tài liệu này mô tả **mã nguồn đang có**, không phải kiến trúc mong muốn. Mọi khẳng định có dẫn file/hàm để kiểm lại.
Phần "Bổ sung từ v2.13–v2.15" ở cuối ghi rõ những gì được thêm trong nhánh `dev/v2.13-v2.15`.

## 1. Tổng quan

Ứng dụng Python một tiến trình, không framework, không cơ sở dữ liệu (đến v2.12). Mọi trạng thái là **file thường**
trong `data/` (dữ liệu người dùng) và `index/` (chỉ mục, lịch sử). Model chạy cục bộ qua **Ollama** (HTTP 127.0.0.1:11434)
và **faster-whisper** (CTranslate2, GPU).

```
                 ┌────────────── app.py (http.server, 127.0.0.1:8765, 1 trang HTML nhúng) ──────────────┐
                 │  /api/ask → rag.answer      /api/check → rag.verify_answer      /api/index → job      │
                 │  /api/process → lecture_tool.process (từng file) → job_index      /api/exam → exam.run │
                 │  auto_loop (60 s) → watch.pending → job_lectures                                      │
                 └──────────────────────────────────────────────────────────────────────────────────────┘
 data/lectures/<môn>/*.m4a
      │  lecture_tool.transcribe  (faster-whisper large-v3, fp16, batch 8, VAD 0.25, preemphasis)
      ▼
 data/lecture_out/<môn>/<bài>/<bài>.segments.jsonl   ← BẢN GỐC, ghi dần (resume được), .meta.json = mốc "xong"
      │  clean_segments (lọc ảo giác Whisper) → apply_glossary (data/glossary/_chung.txt + <môn>.txt)
      │  → .transcript.txt/.srt/.transcript.json, .corrections.tsv
      │  extract_keywords (pymorphy3 + wordfreq)
      │  summarize (map-reduce, qwen3.5:9b qua Ollama, JSON) → .summary.json  (có trường "admin" = thông báo)
      │  write_report → .report.md ;  terms.suggest → data/glossary/<môn>.goi_y.txt
      ▼
 rag.cmd_index: discover(lecture_out, papers, notes) → chunks_from_* → ollama_embed(bge-m3) → index/
      index/chunks.jsonl + emb.npy (float32, L2-norm) + manifest.json (+ bm25_tokens.json cache)
      ghi file tạm + index.commit → os.replace (an toàn khi mất điện)
      ▼
 rag.answer:  expand_query (Qwen dịch VI→RU + từ khoá, JSON)  →  search (RRF dense+BM25+cụm từ)
              → ANSWER_PROMPT (nguồn đánh số [n]) → generate_guarded (chống lặp) → check_citations
              → verify (Qwen, bắt buộc dẫn câu gốc) → quote_found (code đối chiếu câu gốc)
```

## 2. Thành phần

| File | Vai trò | Phụ thuộc chính |
|---|---|---|
| `app/lecture_tool.py` | Phiên âm, làm sạch, glossary, từ khoá, tóm tắt, báo cáo | faster-whisper, av, pymorphy3, wordfreq, requests |
| `app/rag.py` | Cắt đoạn, chỉ mục, tìm kiếm, trả lời, kiểm tra chéo, phân tích đề | numpy, pypdf, openpyxl, requests |
| `app/app.py` | Web UI + API + job nền + tự xử lý ghi âm | stdlib http.server |
| `app/boards.py` | Ảnh chụp bảng → mốc thời gian (EXIF), OCR tuỳ chọn (gemma3:4b) | pillow |
| `app/exam.py` | Bộ ôn thi (thẻ hỏi–đáp + câu gốc) | rag, Ollama |
| `app/terms.py` | Gợi ý glossary từ từ lạ | pymorphy3 |
| `app/watch.py` | Phát hiện ghi âm mới, khoá `.auto.lock` | — |
| `app/eval.py` | Chấm điểm trên `data/eval/questions.txt` | rag |
| `app/bench.py` | So cấu hình Whisper (ký tự/phút) | faster-whisper |
| `app/transcript.py` | Đọc lại lời giảng theo mốc giờ, dịch Nga–Việt, đọc tóm tắt máy | lecture_tool, rag, Ollama |
| `app/study.py` | Từ vựng, sơ đồ tư duy, thẻ khái niệm, tiến độ ôn tập | transcript, exam, Ollama |
| `app/security_check.py` | Kiểm tra cổng, biến môi trường, phiên bản, lỗ hổng gói (gửi tên+phiên bản gói tới PyPI) | requests |
| `setup.ps1`, `*.bat` | Cài môi trường dùng chung `D:\research_assistant\runtime`, khởi chạy | PowerShell, cmd |

## 3. Luồng dữ liệu & định dạng

| Dữ liệu | Nơi lưu | Ai ghi | Ghi chú |
|---|---|---|---|
| Audio gốc | `data/lectures/<môn>/` | người dùng | không bao giờ bị code sửa |
| Bản phiên âm gốc | `<bài>.segments.jsonl` | `transcribe` | **bị xoá khi chạy `--force`** (xem AUDIT A10) |
| Metadata | `<bài>.meta.json` | `transcribe`, `process`, `boards` | `recorded_at` = `creation_time` của file m4a (UTC) |
| Tóm tắt | `<bài>.summary.json` | `summarize` | do LLM viết; có `admin` = thông báo của giảng viên |
| Chỉ mục | `index/{chunks.jsonl,emb.npy,manifest.json}` | `cmd_index` | `manifest.files[key].sig` = size-mtime (+ hash glossary) |
| Lịch sử hỏi | `index/history.jsonl` | `app._save`, `rag.py ask --save` | dữ liệu cá nhân |
| Kết quả eval | `data/eval/results/*.json` | `eval.py run` | |

Loại đoạn (`kind`): `lecture` (cửa sổ ≤ 900 ký tự / ≤ 120 s, gối 1 câu), `summary` (mỗi section + mỗi `admin`),
`board` (ảnh đã OCR), `pdf` (≤ 1200 ký tự/trang), `table` (1 dòng), `note`.

Môn học = thư mục cấp 1 (`rag.subject_of`). Ngày bài = đọc từ **tên file** (`rag.doc_date`).

## 4. Tìm kiếm (thuật toán hiện tại — baseline)

`rag.search` (mốc v2.12):
1. Truy vấn: câu gốc + (nếu không phải tiếng Nga) bản dịch RU + chuỗi từ khoá RU do Qwen sinh (`expand_query`).
2. Mỗi truy vấn → 1 danh sách dense (cosine với bge-m3, query nhúng trên **CPU** `num_gpu=0`) và 1 danh sách BM25
   (k1 = 1,4; b = 0,75; token đưa về lemma bằng pymorphy3).
3. Thêm 1 danh sách "cụm từ" (cặp từ liền nhau/cách 1 từ của truy vấn RU), **trọng số 2**.
4. Ghép bằng **RRF**: Σ w / (60 + rank), mỗi danh sách lấy 60 vị trí đầu, chỉ tính điểm > 0.
5. Đoạn `summary` nhân 0,6; tối đa 2 đoạn summary, mỗi đoạn kéo theo đoạn lời giảng gốc khớp nhất cùng khoảng thời gian.
6. 4 đoạn bài giảng đứng đầu (rank 0–3) được nối thêm **đoạn liền sau** (bỏ phần gối đầu).
7. Lọc: `kinds`, `doc_filter` (chuỗi con tên tài liệu), `subject` (tên thư mục), `exclude_files`.
8. Tuỳ chọn tìm chung chỉ mục luận văn (`search_thesis_index`, ≤ 3 đoạn, ngưỡng sim ≥ max(0,45, best−0,12)).

## 5. Sinh và kiểm chứng câu trả lời

- `ANSWER_PROMPT`: chỉ dùng nguồn đánh số, mỗi câu phải có [n], có ngày bài trong tiêu đề nguồn, có "Today is …".
- `check_citations`: gỡ [n] không tồn tại. `normalize_citations`: chuyển [n] đứng sau dấu chấm về trước.
- `verify`: model kiểm tra (mặc định **cùng** `qwen3.5:9b`) gán `supported|partial|unsupported|off_topic`
  và phải trả `quote` nguyên văn; code `quote_found` kiểm tra quote có trong nguồn được trích (cho lệch ≤ 1 từ dài,
  chặn cặp trái nghĩa). Không có quote hợp lệ → `unverified`.
- Web: trả lời trước (`/api/ask`), kiểm tra sau (`/api/check`).

## 6. Tài nguyên & đồng thời

- Một `LLM_LOCK` cho mọi việc dùng Ollama; một `JOB` nền tại một thời điểm; khi có job, `/api/ask` trả 409.
- Whisper large-v3 fp16 và Qwen 9B không cùng nằm trên GPU 8 GB: `process` xoá `_MODEL_CACHE` trước bước tóm tắt.
- `OLLAMA_MAX_LOADED_MODELS=2`: bge-m3 (CPU) + 1 model GPU.
- Chỉ mục nạp toàn bộ vào RAM (`_INDEX_CACHE`), đọc lại khi `manifest.json` đổi; BM25 dựng lại khi danh sách id đổi.

## 7. Bảo mật (giữ nguyên, không thay đổi trong v2.13–v2.15)

Chỉ nghe 127.0.0.1; kiểm `Host`, `Origin`, `Sec-Fetch-Site`, `Content-Type: application/json` cho POST; CSP `default-src 'self'`;
đường dẫn media kiểm từng phần (`safe_under`); `.gitignore` chặn `data/`, `index/`, audio, ảnh, zip.

---

## 8. Bổ sung từ v2.13–v2.15 (nhánh `dev/v2.13-v2.15`)

Trạng thái: ✅ có trong mã · 🚧 đang làm (chưa có trong mã).

| Module mới | Vai trò | Ghi dữ liệu ở |
|---|---|---|
| ✅ `app/metrics.py` | Hàm tính chỉ số thuần (Recall@k, MRR, citation P/R, abstention, P50/P95, bootstrap) | — |
| ✅ `app/evalset.py` | Định dạng bộ câu hỏi mở rộng (ID, CAT, SPLIT, STATUS…), chia dev/test ổn định, sinh ứng viên `pending_review` | `data/eval/candidates_*.txt` (file mới) |
| ✅ `app/runinfo.py` | Ảnh chụp cấu hình mỗi lần chạy (model, hash prompt, glossary, dataset, git commit, chỉ mục) + đo RAM/VRAM | trong file kết quả eval |
| ✅ `app/ablation.py` | `eval.py ablate`: so nhiều cấu hình tìm trên cùng truy vấn đã dịch + nhúng một lần | `data/eval/results/*-ablate*.json` |
| ✅ `app/feedback.py` | Lưu phản hồi người dùng (append-only) | `data/feedback/feedback.jsonl` |
| ✅ `app/query_understanding.py` | Phân loại ý định + nhận diện môn, ngày, số bài, ký hiệu, thuật ngữ (luật, không LLM) | — |
| ✅ `app/retrieval.py` | Cấu hình truy xuất (`RetrievalConfig`), xếp hạng thuần `rank_hits` (baseline = thuật toán v2.12), bộ lọc metadata, mở rộng ngữ cảnh, khử trùng lặp | — |
| ✅ `app/rerank.py` | Giao diện reranker; backend ONNX cục bộ **tắt mặc định**, không tự tải model | — |
| ✅ `app/verification.py` | 5 trạng thái SUPPORTED / PARTIALLY_SUPPORTED / INFERRED / CONTRADICTED / NOT_FOUND | — |
| ✅ `app/lecture_dates.py` | Ngày bài giảng có nguồn gốc (tên file, metadata audio, file khai báo) + phát hiện mâu thuẫn | đọc `data/lecture_dates.json` (tuỳ chọn) |
| ✅ `app/assignments.py` | Phát hiện, phân loại, theo dõi nhiệm vụ; quy đổi hạn theo ngày bài; mâu thuẫn; xuất MD/ICS | `data/assignments/assignments.db` (SQLite) |

Nguyên tắc chung của phần bổ sung: **cấu hình mặc định giữ đúng hành vi v2.12** cho phần trả lời; mọi thứ mới
ghi vào file/thư mục mới; không sửa, không xoá file dữ liệu có sẵn.
