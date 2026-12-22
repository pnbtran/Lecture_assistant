# Đánh giá bảo mật & quyền riêng tư — v2.14 Advanced RAG

Theo AGENTS.md mục 14. Phạm vi: `app/retrieval.py`, `app/query_understanding.py`, `app/rerank.py`, `app/verification.py`,
`app/ablation.py`, thay đổi trong `app/rag.py`, `app/app.py`, `app/eval.py`.

| Mục | Nội dung |
|---|---|
| Tài sản | Chỉ mục bài giảng (`index/lecture-v2`), câu hỏi, câu trả lời, kết quả eval (`data/eval/results`, riêng tư) |
| Biên tin cậy | Trình duyệt → `/api/ask` (đã có phiên, Host/Origin, JSON) · mã → Ollama 127.0.0.1 (qua `offline.py`) · mã → thư mục model reranker do người dùng đặt |
| Luồng dữ liệu mới | Câu hỏi → luật hiểu câu hỏi (trong bộ nhớ) → bộ lọc metadata → xếp hạng. Không có luồng ra ngoài máy. Kết quả ablation ghi file mới trong `data/eval/results` (không ghi đè, mở bằng `"x"`) |
| Quyền | Không thêm route web; `/api/ask` nhận thêm `date_from`, `date_to` (ISO, kiểm tra), `only` (danh sách loại cố định). Không ghi file khi hỏi. Reranker chỉ **đọc** `RAG_RERANK_DIR` |
| Mạng | Không có kết nối mới. Reranker: không tải, không `trust_remote_code`, chỉ ONNX + tokenizer.json cục bộ, chạy CPU |
| Dependency | Không thêm gói. `onnxruntime`, `tokenizers` đã có trong lock (phụ thuộc faster-whisper); thiếu thì reranker tự tắt |
| Luận văn | `search(thesis=True)` vẫn `PermissionError` (giữ nguyên v2.12.2). Không đọc dữ liệu thesis |
| Log | Chỉ in tên cấu hình / lý do reranker tắt; không in câu hỏi, đường dẫn hay nội dung |

## Rủi ro và giảm thiểu

| Rủi ro | Giảm thiểu | Kiểm thử |
|---|---|---|
| Đổi xếp hạng làm hỏng câu đang đúng | Mặc định `baseline` = v2.12; chứng minh tương đương trên 60 bộ dữ liệu ngẫu nhiên × 4 giá trị k | `test_retrieval.TestBaselineEquivalence` |
| Preset lạ qua biến môi trường | Tên ngoài danh sách → `ValueError` (từ chối, không đoán) | `test_default_preset_is_baseline` |
| Đầu vào lọc độc hại / sai | Ngày phải ISO, `from ≤ to`; loại nguồn trong tập cố định → 400 | `test_app_api.test_v214_date_and_kind_filters` |
| Lọc ngày loại mất tài liệu không có ngày | Chỉ khi người dùng chọn ngày; `auto_filter` tắt mặc định | `TestMetadataFilter` |
| Model reranker độc hại / hỏng | Không tự tải; lỗi nạp → tắt, tìm kiếm như baseline | `TestRerankLoader`, `test_reranker_reorders_head` |
| Trạng thái kiểm chứng “nâng bậc” sai | Mã chỉ hạ bậc so với model kiểm tra | `test_never_upgrades` |
| Câu trích tiếng Việt bị đổi nghĩa vẫn được nhận (Audit H3) | Câu trích tiếng Việt phải gần nguyên văn (≥ 90 % chuỗi từ liên tiếp) | `test_vietnamese_quote_changed_meaning_rejected` |

## Chưa kiểm được
- Chạy trên Windows với Ollama/GPU và chỉ mục thật (môi trường kiểm thử không có) → chưa có số chất lượng/độ trễ.
- Reranker với model thật (chưa có model cục bộ đã duyệt).
- Kiểm tra số liệu (`numbers_supported`) có thể hạ bậc nhầm khi lời giảng đọc số bằng chữ («шестнадцатого») — cần đo trên dữ liệu thật.

## Quay lui
Bỏ `RAG_RETRIEVAL_PRESET` (về baseline). Toàn bộ v2.14: `git revert <commit v2.14>` trên nhánh dev — không có migration dữ liệu.
