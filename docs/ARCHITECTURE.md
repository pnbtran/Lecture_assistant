# Kiến trúc Lecture Assistant · v2.17.2-dev

Bản bảo trì 31/12/2026. Xem [kết quả đo và cách phục hồi](STABILIZATION.md) và [chính sách dự án](security/SECURITY_POLICY.md). Những nhận xét về v2.12 trong báo cáo cũ có thể đã lỗi thời.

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

## Bảo trì sau II.1–II.6

| Câu hỏi | Đọc ở đâu | Điều cần giữ |
|---|---|---|
| Hai môn có bài trùng tên? | `lecture_media.resolve`, `app.source_payload`, `boards.py`, `integrity.py` | Dùng môn, tên bài và nguồn. Nếu còn nhiều ứng viên thì yêu cầu làm rõ nguồn trước khi gắn âm thanh hoặc ảnh. Liên kết cũ không được sửa tự động. |
| Ngày được lấy từ đâu? | `document_rules.py`, `lecture_dates.py` | Quy tắc tên tệp và thư mục dùng chung nằm trong `document_rules`. Xử lý ngày không cần nạp RAG. |
| Web và Watcher gọi gì? | `lecture_jobs.run` và `build_index` | Bên gọi giữ khóa. Danh sách trống xử lý 0 bài, còn `pending=None` quét cả kho. Giao diện nhận tiến độ qua `progress`. |
| Lưu cài đặt bị lỗi? | `lecture_settings.py`, `safe_files.py` | Đọc lỗi dùng mặc định. Lưu từ web trả 409 nếu cấu hình hỏng, 500 nếu lỗi I/O. Giữ bản cũ và kiểm tra trước khi sửa. Khóa đọc–sửa–ghi chỉ áp dụng trong một tiến trình. |
| Khi nào nhả Whisper? | `lecture_tool.model_session`, `release_model`, `retranscribe.retry_session` | Dọn cache khi thoát phiên hoặc trước lúc tóm tắt bằng Ollama. Khóa model trong tiến trình khác với khóa tệp của Watcher. CUDA có thể còn giữ bộ nhớ. |

## Kiểm tra trước khi tách module

Từ thư mục gốc, dùng Python 3.12 của dự án trong PowerShell.

```powershell
& $py -B -m unittest discover -s tests -p test_architecture.py
```

- Kiểm tra tĩnh các tệp Python trực tiếp trong `app/`. Không nạp model hay mở web. Import trong nhánh điều kiện, khối try và thân lớp được tính trước khi gọi hàm. Không phân tích import động, package con hoặc các hàm được gọi lúc khởi tạo.
- Không cho phép vòng import cấp module. Khi báo lỗi, lần theo chuỗi module trong thông báo. Tách quy tắc chung hoặc truyền hàm xử lý từ bên gọi. Không để module nghiệp vụ nạp `app.py`, kể cả trong hàm.
- Mốc II.6 có 44 module, 75 quan hệ import ngoài hàm và 122 quan hệ khi tính cả trong hàm. Mỗi cặp có hướng chỉ tính một lần. Bộ test không giới hạn số module.
- Có 18 quan hệ thuộc vòng khi tính cả import trong hàm. Năm cặp hai chiều còn lại là `ablation ↔ eval`, `integrity ↔ lecture_tool`, `integrity ↔ transcript`, `lecture_tool ↔ review` và `lecture_tool ↔ terms`. Các cạnh của vòng dài hơn cũng được kiểm tra trong `KNOWN` của `tests/test_architecture.py`.
- Nếu tách thành công, xóa đúng các cạnh đã hết thuộc vòng khỏi `KNOWN` trong cùng thay đổi. Nếu có cạnh mới, kiểm tra trách nhiệm của hai module trước khi duyệt. Sau đó chạy toàn bộ kiểm thử và kiểm tra phục hồi.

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
