# Lộ trình v2.13 → v3.0

**Tạm dừng phát triển tính năng.** Đã hợp nhất Bảo trì II qua PR #18. Xem [kết quả và điều kiện nghiệm thu còn mở](STABILIZATION.md). Trước khi phát hành ổn định, ưu tiên kiểm tra bài dài sau gián đoạn, đối chiếu trích dẫn và phục hồi trên thiết bị độc lập.

Sau nghiệm thu, ưu tiên từ điển cá nhân và thuật ngữ chuyên ngành Nga–Việt cho v2.18. Các mục bên dưới ghi lại kế hoạch và trạng thái ở từng thời điểm.

Mỗi mục: **Vấn đề · Nguyên nhân · Giải pháp · File · Tài nguyên · Rủi ro · Kiểm thử · Nghiệm thu.**
ID trong ngoặc tham chiếu `AUDIT_REPORT.md`. “Tài nguyên” là **ước tính trước khi đo** trừ khi ghi “đã đo”.
Nguyên tắc chung: mọi thay đổi bật/tắt được bằng cấu hình; mặc định chỉ đổi khi eval cho bằng chứng; không ghi đè dữ liệu gốc.

Trạng thái: ✅ đã làm trong nhánh `dev/v2.13-v2.15` · 🚧 đang làm · 🔜 đề xuất.

---

## v2.13 — Evaluation & Reliability ✅

| | |
|---|---|
| Vấn đề | Không biết một thay đổi làm tốt lên hay xấu đi (R4, R5); kết quả eval không gắn với cấu hình/commit/dữ liệu |
| Nguyên nhân | 11 câu, 2 bài; chỉ found@8 + MRR; không lưu hash prompt/glossary/dataset/commit; không có phản hồi người dùng |
| Giải pháp | `metrics.py` (Recall@1/3/5, MRR, citation P/R, correctness, faithfulness, hallucination, abstention, P50/P95, peak RAM/VRAM); định dạng bộ câu hỏi mở rộng (ID, CAT, SPLIT, STATUS, ORIGIN, REF) tương thích ngược; chia dev/test ổn định theo hash; ứng viên từ lịch sử/phản hồi luôn `pending_review`; phản hồi trên web lưu `data/feedback/feedback.jsonl`; `runinfo.py` ảnh chụp cấu hình; `eval.py compare A B` với khoảng tin cậy bootstrap |
| File | mới: `app/metrics.py`, `app/evalset.py`, `app/runinfo.py`, `app/feedback.py`, `tests/`; sửa: `app/eval.py`, `app/app.py` (nút phản hồi, `id` cho lịch sử) |
| Tài nguyên | Không thêm thư viện, không thêm model. Đo RAM bằng `ctypes` (Windows) / `resource` (Linux); VRAM qua `ollama /api/ps` và `nvidia-smi` nếu có |
| Rủi ro | Bộ câu hỏi vẫn nhỏ cho tới khi bạn duyệt ứng viên → kết luận yếu; chỉ số do LLM chấm (faithfulness) mang thiên vị của model chấm |
| Kiểm thử | Unit test cho mọi hàm chỉ số, parser cũ/mới, chia split, ứng viên; integration test `eval.py run --fast` với Ollama giả lập |
| Nghiệm thu | `questions.txt` cũ chạy được, kết quả cũ đọc được; mỗi file kết quả có `run_config`; `compare` in delta + CI; mọi test xanh |

## v2.14 — Advanced RAG ✅ mã + kiểm thử · ⏳ chưa đo trên máy thật (mặc định vẫn là baseline)

| | |
|---|---|
| Vấn đề | Ghép nhầm nội dung giữa bài/môn (H6, H7); xác nhận vòng tròn qua bản tóm tắt (H2); kiểm quote yếu với tiếng Việt và số liệu (H3, H5); bài tháng 12 không có ngày (A1) |
| Nguyên nhân | Xếp hạng nằm trong một hàm lớn khó thử nghiệm; không có bộ lọc ngày/loại; verify chỉ kiểm sự tồn tại của quote |
| Giải pháp | `query_understanding.py` (ý định, môn, ngày, số bài, ký hiệu, thuật ngữ — luật, không LLM); `retrieval.py`: `rank_hits` thuần (baseline = v2.12, có test tương đương), RRF cấu hình (k, trọng số, độ sâu, chuẩn hoá theo số truy vấn), lọc metadata (môn, ngày, loại, nguồn), mở rộng ngữ cảnh (lân cận ±N, cửa sổ thời gian “parent”), khử trùng lặp; `rerank.py` (ONNX cục bộ, tắt, không tự tải); `verification.py` 5 trạng thái + kiểm số/ký hiệu + hạ bậc nguồn tóm tắt; `eval.py ablate` so các cấu hình trên **cùng** truy vấn đã cache; sửa `doc_date` đọc `YYMMDD_`; đọc chỉ mục luận văn **không ghi** |
| File | mới: `app/query_understanding.py`, `app/retrieval.py`, `app/rerank.py`, `app/verification.py`; sửa: `app/rag.py`, `app/eval.py`, `app/app.py` (hiện trạng thái kiểm chứng) |
| Tài nguyên | Baseline/RRF/lọc/mở rộng: không tốn thêm model. Reranker bge-reranker-v2-m3 (~568 triệu tham số, công bố): ONNX fp32 ~2,2 GB đĩa, ~2,5–3 GB RAM khi chạy CPU, độ trễ chưa đo — **chỉ bật khi RAM ≥ 16 GB và đo P95** |
| Rủi ro | Đổi xếp hạng làm hỏng câu đang đúng → giữ baseline mặc định; lọc ngày sai khi ngày bài sai (A2) → bộ lọc chỉ áp dụng khi người dùng chọn hoặc `auto_filter` bật |
| Kiểm thử | Test tương đương baseline trên dữ liệu tổng hợp; test từng bộ lọc, mở rộng, khử trùng; test 5 trạng thái; test `doc_date` |
| Nghiệm thu | Cấu hình mới chỉ thành mặc định khi trên tập **test**: Recall@5 hoặc MRR tăng và CI bootstrap 95 % của chênh lệch không chứa 0, Hallucination không tăng, P95 tăng < 30 % (xem `EVALUATION_PLAN.md`). Đến thời điểm bàn giao: **chưa có số đo trên máy thật → baseline giữ nguyên** |

## v2.15 — Academic Assignment Intelligence ✅ mã + kiểm thử · ⏳ chưa chạy trên ghi âm thật

| | |
|---|---|
| Vấn đề | Yêu cầu của thầy (bài tập, hạn nộp, thi, bảo vệ) nằm rải rác trong ghi âm; tóm tắt LLM hay nhầm việc làm trong lớp với việc về nhà (README §9) |
| Nguyên nhân | Chỉ có trường `admin` do LLM viết, không có câu gốc, không có trạng thái, không quy đổi hạn theo ngày bài |
| Giải pháp | `assignments.py`: phát hiện bằng luật tiếng Nga trên bản phiên âm gốc (phủ định, câu hỏi, gợi ý, bắt buộc/không bắt buộc, trong lớp/về nhà); quy đổi hạn **theo ngày bài** (`lecture_dates.py`: tên file / metadata / khai báo, báo mâu thuẫn); không suy “buổi tới” khi chưa có `data/schedule.json`; SQLite có lịch sử thay đổi; phát hiện trùng/đổi hạn/huỷ/bổ sung; tab web; xuất Markdown + ICS cục bộ; tích hợp sau bước phiên âm |
| File | mới: `app/assignments.py`, `app/lecture_dates.py`, `tests/test_assignments.py`; sửa: `app/app.py`, `app/watch.py` (qua `job_lectures`) |
| Tài nguyên | Luật thuần Python, sqlite3 có sẵn; < 1 s mỗi bài (chưa đo trên máy thật). Mô tả tiếng Việt bằng LLM cục bộ là **tuỳ chọn** (`--llm`) |
| Rủi ro | Luật bỏ sót cách nói lạ (recall thấp) hoặc bắt nhầm câu ví dụ; không tách người nói → câu của sinh viên có thể bị bắt nhầm (đánh dấu `speaker_role=unknown`) |
| Kiểm thử | 40+ ca tổng hợp: phủ định, câu hỏi sinh viên, đổi hạn, huỷ, thời gian tương đối, bài cũ; P/R/F1 trên bộ ca tổng hợp và trên nhãn của bạn (`assignments.py eval`) |
| Nghiệm thu | Không tạo hạn khi thiếu căn cứ; không ghi đè nhiệm vụ đã xác nhận; mọi nhiệm vụ có câu gốc + mốc thời gian; F1 trên nhãn thật sẽ báo cáo sau khi bạn duyệt ≥ 30 phát hiện |

---

## v2.16 — Data hygiene & an toàn dữ liệu ✅ mã + kiểm thử tổng hợp · ⏳ chưa đo trên máy thật

Đã làm: `data/exclude.txt`; `--force` giữ bản cũ; mục “Ngày bài giảng” và một bảng ngày dùng chung; chuẩn hoá NFC; tiến độ
dạng số trên web; log không còn tên bài và lỗi thô. `--llm auto` chỉ dùng Ollama và KaTeX đã bỏ từ trước.
Khác kế hoạch: web hiện tiến độ qua `app/progress.py` thay cho việc đưa stderr lên trang, vì stderr có thể chứa đường dẫn riêng.
Bổ sung (duyệt 22/12/2026): cảnh báo số liệu trên thẻ khái niệm (`app/quantities.py`).
Còn lại: số đo trước/sau trên bộ câu hỏi thật, kiểm thử Windows, CodeQL.

| | |
|---|---|
| Vấn đề | A3 (bài trùng), A5 (`--force` xoá bản gốc), A2 (ngày mâu thuẫn), `--llm auto` có thể gửi ra ngoài, KaTeX CDN, log stderr không hiện trên web |
| Nguyên nhân | Thiết kế ban đầu ưu tiên tiện; chưa có danh sách loại trừ |
| Giải pháp | `data/exclude.txt` (danh sách bài bỏ khỏi chỉ mục, **không xoá file**); `--force` đổi tên bản cũ thành `.segments.bak-<thời gian>.jsonl`; trang “Ngày bài giảng” để xác nhận ngày khi mâu thuẫn; `--llm auto` chỉ dùng Ollama trừ khi có `RA_ALLOW_CLOUD=1`; đóng gói KaTeX cục bộ hoặc bỏ; `_Tee` cho cả stderr |
| File | `rag.py`, `lecture_tool.py`, `exam.py`, `app.py` |
| Tài nguyên | Không đáng kể |
| Rủi ro | Đổi hành vi mặc định của `--llm auto` — **cần bạn đồng ý** |
| Kiểm thử | Unit test cho loại trừ, backup trước `--force`, chặn cloud |
| Nghiệm thu | Không còn đường xoá bản gốc; bài trong `exclude.txt` không xuất hiện trong nguồn |

### Backlog kỹ thuật (ghi nhận 22/12/2026, làm cùng lần dựng lại `index/lecture-v2`)

| Hạng mục | Nội dung | Nghiệm thu |
|---|---|---|
| Chuẩn hoá NFC trong `rag.py` | `tokenize` (BM25, `TOKEN_RE`) và `_qtoks` (`quote_found`) chuẩn hoá NFC trước khi tách từ; thêm **phiên bản bộ tách từ** vào khoá cache `bm25_tokens.json` để cache cũ tự hết hạn | Kiểm thử hồi quy NFC = NFD cho tiếng Nga (й, ё) và tiếng Việt; `eval.py run --fast` + `eval.py ablate` trước/sau trên cùng chỉ mục: Recall@k và MRR không đổi (dữ liệu hiện có đều đã ở dạng NFC — kiểm 22/12: 35/35 tệp) |
| Không đổi trong bản vá bảo mật | Cơ chế truy xuất giữ nguyên; SHA-256 trong `claude_web.catalog()` (mã nhận diện tệp) và digest nội dung duyệt (trình duyệt cũng tính SHA-256) giữ nguyên, không đổi thuật toán chỉ để tắt cảnh báo | — |

## v2.17 — Chất lượng phiên âm ✅ mã P0 + kiểm thử tổng hợp · ⏳ chưa đo trên máy thật

Đã làm: sửa mất dữ liệu khi chạy tiếp; đánh dấu chỗ cần kiểm tra; sửa tay và phiên âm lại từng đoạn; bộ đo có bản chép tay.
Còn lại: chép tay ít nhất 30 đoạn, quyết định VAD và mốc giờ, từ điển cá nhân (P1), tách người nói và phân loại nội dung (P2).
Chi tiết: [audit](TRANSCRIPTION_AUDIT.md) · [benchmark](TRANSCRIPTION_BENCHMARK.md) · [kế hoạch](TRANSCRIPTION_IMPROVEMENT_PLAN.md).

## Chờ xếp lịch — Công thức & sơ đồ kết cấu (trước đây là v2.17) 🔜

| | |
|---|---|
| Vấn đề | Công thức thầy viết bảng không có trong audio; PDF công thức đọc một phần; OCR ảnh bảng (gemma3:4b) “thử nghiệm” |
| Nguyên nhân | Không có kênh hình ảnh đáng tin; pypdf không giữ cấu trúc toán |
| Giải pháp | Bộ chấm OCR riêng (ảnh bảng có nhãn tay); thử model thị giác cục bộ vừa 8 GB (vd. dòng Qwen-VL cỡ 7B lượng tử 4-bit — **phải đo VRAM trước**); chuẩn hoá ký hiệu (EI, ω, Σ) và liên kết ảnh ↔ đoạn lời giảng; sơ đồ kết cấu: chỉ mô tả + gắn nhãn thủ công ở giai đoạn đầu |
| File | `boards.py`, mới `app/formulas.py` |
| Tài nguyên | VRAM 5–7 GB khi OCR (ước tính), chạy tách khỏi Qwen; không chạy cùng lúc phiên âm |
| Rủi ro | Model thị giác nhỏ đọc sai công thức → luôn hiển thị ảnh gốc cạnh văn bản |
| Kiểm thử | 30 ảnh bảng có nhãn tay; CER cho ký hiệu |
| Nghiệm thu | CER công thức < ngưỡng bạn chấp nhận; không công thức OCR nào được dùng làm “SUPPORTED” nếu chưa xác nhận |

## v2.18 — Học tiếng Nga chuyên ngành 🔜

| | |
|---|---|
| Vấn đề | Thuật ngữ RU–VI do LLM sinh mỗi lần, không nhất quán; không có lịch ôn |
| Nguyên nhân | Không có từ điển song ngữ có nguồn |
| Giải pháp | `data/termbase.sqlite`: thuật ngữ (lemma, dạng hay gặp, nghĩa VI do bạn duyệt, câu ví dụ có mốc audio); ôn ngắt quãng (SM-2) cục bộ; đoạn audio phát âm từ chính bài giảng |
| File | mới `app/termbase.py`; `terms.py`, `exam.py` |
| Tài nguyên | Không thêm model |
| Rủi ro | Công sức duyệt nghĩa |
| Kiểm thử | Unit test lịch ôn, trích câu ví dụ |
| Nghiệm thu | Mọi nghĩa hiển thị có trạng thái duyệt; câu ví dụ có mốc audio phát được |

## v2.19 — Kiểm tra bài tập trước khi nộp 🔜

| | |
|---|---|
| Vấn đề | Cần đối chiếu bài làm với yêu cầu của thầy và phương pháp trong bài giảng |
| Nguyên nhân | Chưa có liên kết bài làm ↔ nhiệm vụ (v2.15) ↔ bài giảng |
| Giải pháp | Đọc bài làm (PDF/XLSX), tách bước, đối chiếu từng yêu cầu trong `assignments.db` (định dạng, phần mềm, tiêu chí); kiểm thứ nguyên/đơn vị đơn giản (bộ đơn vị tự viết, không thêm thư viện); báo “thiếu / có thể sai / không kiểm được” kèm nguồn |
| File | mới `app/checker.py`; dùng `rag.analyze_task` |
| Tài nguyên | Như phân tích đề hiện tại (~20–30 s/bước, số cũ trong README) |
| Rủi ro | Báo sai “đúng” → chỉ dùng nhãn “không phát hiện vấn đề”, không bao giờ “bài đúng” |
| Kiểm thử | Bài mẫu có lỗi cài sẵn |
| Nghiệm thu | Phát hiện ≥ 80 % lỗi cài sẵn trong bộ mẫu; 0 câu khẳng định “đúng” |

## v2.20 — Bộ nhớ học kỳ 🔜

| | |
|---|---|
| Vấn đề | Kiến thức nối nhiều buổi; câu hỏi “thầy đã nói gì về X trong cả học kỳ” |
| Nguyên nhân | Chỉ mục phẳng theo đoạn |
| Giải pháp | Ghi chú theo chủ đề/môn tích luỹ (có nguồn), dòng thời gian khái niệm; “có gì mới so với buổi trước”; câu hỏi đa buổi lấy theo từng bài rồi tổng hợp |
| File | mới `app/memory.py`; `retrieval.py` |
| Tài nguyên | Thêm 1 lần LLM/bài sau xử lý |
| Rủi ro | Tích luỹ lỗi tóm tắt → mọi ghi chú phải có nguồn gốc và trạng thái kiểm chứng |
| Kiểm thử | Câu hỏi đa buổi trong bộ eval (CAT multi_lecture) |
| Nghiệm thu | Recall đa buổi tăng có ý nghĩa thống kê so với v2.14 |

## v3.0 — Hợp nhất kiến trúc 🔜

| | |
|---|---|
| Vấn đề | `rag.py`/`app.py` quá lớn; cấu hình rải rác ở biến môi trường; job không bền vững |
| Nguyên nhân | Tăng trưởng theo tính năng |
| Giải pháp | Gói `lecture_assistant/` (ingest, index, retrieve, generate, verify, tasks, web); `config.toml` (đọc bằng `tomllib` có sẵn từ Python 3.11); hàng đợi việc trong SQLite (làm tiếp sau khi tắt); cổng kiểm tra chất lượng: `eval.py gate` trước mỗi merge |
| File | toàn bộ (chuyển dần, giữ lệnh cũ làm lớp tương thích) |
| Tài nguyên | Không thêm model |
| Rủi ro | Hồi quy diện rộng → chỉ làm khi bộ eval ≥ 50 câu đã duyệt và test bao phủ luồng chính |
| Kiểm thử | Toàn bộ test + eval gate |
| Nghiệm thu | Mọi lệnh/bat cũ còn chạy; chỉ số trên tập test không giảm |
