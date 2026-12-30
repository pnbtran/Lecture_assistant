# Kiến trúc Lecture Assistant · v2.17.2-dev

Bản bảo trì 30/12/2026. Xem [kết quả đo và cách phục hồi](STABILIZATION.md) và [chính sách dự án](security/SECURITY_POLICY.md). Những nhận xét về v2.12 trong báo cáo cũ có thể đã lỗi thời.

## Bắt đầu đọc mã

| Khi cần kiểm tra | Điểm vào trong `app/` | Nơi xử lý chính |
|---|---|---|
| Mở web, quyền phiên, việc nền | `app.py`, `H`, `Server`, `job_lectures` | `_page()` ghép `ui/index.html`, `style.css` và sáu tệp JavaScript theo thứ tự cố định |
| Trang đọc, công thức, thẻ, ngày | `ui/core.js` | `reader.js`, `math.js`, `study.js`, `quiz.js`, `dates.js`. Khởi động lại sau khi sửa |
| Ghi âm và tóm tắt | `lecture_tool.process` | `transcribe`, `summarize`, `lecture_terms.py`, `safe_files.py` |
| Tự xử lý | `watch.pending`, `app.auto_loop` | Web và tiến trình theo dõi dùng chung khóa hệ điều hành trên `.auto.lock`. Tệp còn sau khi đóng là bình thường. CLI trực tiếp cần chạy riêng |
| Chỉ mục và tìm kiếm | `rag.cmd_index`, `load_index_cached`, `search_prepared` | `lexical.py` tách từ và tính BM25, `retrieval.py` xếp hạng cùng độ gần vector. `rag.py` quản lý cache và gọi Ollama |
| Hỏi đáp | `rag.answer` | `citations.py` tách nhận định và tìm câu trích. `verification.py` phân loại. `evidence.py` kiểm tra dấu, đơn vị và biểu thức cùng `quantities.py` |
| Dịch, thẻ | `transcript.py`, `study.py` | Cảnh báo dịch tính lại từ hai văn bản. Thẻ đã lưu vẫn mở được khi tóm tắt cũ hết hạn |
| Nhiệm vụ | `assignments.py` | `assignment_rules.py` nhận diện, phân loại và tính hạn. `assignments.connect` từ chối schema mới hơn trước khi tạo bảng |

## Dữ liệu cần giữ

1. `data/lectures/<môn>/` chứa ghi âm. Giữ tên riêng cho từng bài kể cả khi đổi đuôi. `data/lecture_out/<môn>/<bài>/` chứa bản máy, bản sửa, mức âm thanh và các tệp dẫn xuất. Không dọn thư mục này như cache.
2. `.segments.jsonl` ghi nối từng đoạn. `.resume.json` nhận diện âm thanh mới bằng SHA-256. Sau khi ghi hết, đồng bộ tệp rồi mới công bố `.meta.json` chứa số đoạn. Bản cũ thiếu mã nguồn chỉ có thể kiểm tra một phần. `review.py` lưu bản sửa riêng. Khi chạy `--force` cặp segments và meta cũ được đổi tên trước khi ghi.
3. Tóm tắt lưu từng phần vào `.summary.json.partial`. Khóa gồm đoạn đã chia, môn, ngôn ngữ, câu lệnh, tên model và cấu hình ngữ cảnh. Chỉ thay bản hoàn chỉnh khi đã tổng hợp xong. `summary_current` kiểm tra bản máy, từ điển và lịch sử sửa. Với bản cũ thiếu chữ ký, thời gian sửa tệp chỉ là dấu hiệu. Dùng lại cùng tên model cho trọng số khác cần chủ động đánh giá lại.
4. `index/lecture-v2/` chứa vector, đoạn văn, metadata và lịch sử riêng tư. `index.commit` đánh dấu lượt ghi cần hoàn tất. Khi bị khóa, không đọc lẫn hai phiên bản. Cache BM25 xét thứ tự và nội dung đầy đủ. **Cập nhật chỉ mục** sau khi sửa nguồn. Chỉ mục cũ không tự theo dõi mọi thay đổi ngoài ứng dụng.
5. Giữ cả `data/assignments/assignments.db`, ngày đã duyệt, lịch, môn, bộ thẻ, phản hồi, bản dịch và các bản sao. Dừng mọi tiến trình ghi trước khi sao lưu cả `data/` và `index/`.

## Chạy cục bộ và thay model

- `start_assistant.bat` dùng `RA_PYTHON` và `RA_OLLAMA` hoặc runtime bên cạnh dự án. `app.py` nghe ở `127.0.0.1:8765` mặc định. Trình duyệt đổi mã mở dùng một lần lấy phiên 30 phút. `--no-browser` không tự mở phiên.
- `offline.py` giới hạn Ollama ở loopback, kiểm tra model cục bộ. Web dùng Ollama và MathML nội bộ. Luồng Claude tùy chọn nằm riêng ở CLI, không dùng trong quy trình bảo trì này.
- Web dùng Whisper `large-v3` và tóm tắt mặc định `qwen3.5:9b`. CLI có `--model`, `--model-dir` và `--llm-model`. Chỉ dùng trọng số đã có tại máy. Giữ cấu hình cũ và thử trên bài riêng trước khi đổi.
- Đặt `RAG_CHAT_MODEL`, `RAG_VERIFY_MODEL`, `RAG_SECOND_MODEL` trước khi mở ứng dụng. Hai model sinh hiện được phép là `qwen3.5:9b` và `gemma3:4b`. `RAG_EMBED_MODEL` dùng `bge-m3` hoặc `bge-m3:latest`. Thay model nhúng phải dựng lại chỉ mục và kiểm tra kích thước vector. Model khác cần rà soát danh sách cho phép, định dạng đầu ra, chất lượng và VRAM.
- Trên GPU 8 GB, tránh để hai tác vụ suy luận chạy đồng thời. Theo dõi VRAM toàn máy. Phiên âm nhả cache Whisper trước bước tóm tắt bằng Ollama. `LECTURE_TOOL_NUM_CTX` mặc định 8192 cho bước tóm tắt.

## Các module liên quan

| Module | Vai trò | Ghi dữ liệu ở |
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
| ✅ `app/assignments.py` | Lưu và quét nhiệm vụ cùng `assignment_rules.py`, quy đổi hạn theo ngày bài; mâu thuẫn; xuất MD/ICS | `data/assignments/assignments.db` (SQLite) |
| ✅ `app/progress.py` (v2.16) | Tiến độ dạng số của việc nền; chỉ nhận tên bước cố định và hai con số | — |
| ✅ `app/quantities.py` (v2.16) | Đọc số liệu, dấu âm, đơn vị, công thức trong câu Nga/Việt; dùng cho cảnh báo số liệu của thẻ khái niệm (chỉ so trị tuyệt đối) và chấm số liệu phiên âm (v2.17.1, có so dấu) | — |
| ✅ `app/integrity.py` (v2.17) | Cờ cho từng đoạn, khoảng trống, đầu/cuối tệp; đo mức âm thanh | `<bài>.levels.json` |
| ✅ `app/review.py` (v2.17) | Bản sửa của người học, chồng lên bản máy khi đọc (`lecture_tool.load_segments`). Bản sửa không có lời chỉ có tác dụng ở chỗ máy không hiện lời nào (v2.17.1), trừ loại `removed`: người học bỏ câu máy bịa, trang đọc vẫn hiện gạch ngang (v2.17.2) | `<bài>.review.json`, `<bài>.retry.json` |
| ✅ `app/retranscribe.py` (v2.17) | Phiên âm lại một đoạn bằng nhiều cấu hình | qua `review.py` |
| ✅ `app/asr_eval.py` (v2.17) | WER, CER, bỏ sót, đúng số liệu và dấu… trên đoạn có bản chép tay; bỏ qua ca không hợp lệ, kèm lý do | `data/eval/asr/`, `data/eval/results/asr-*.json` |
