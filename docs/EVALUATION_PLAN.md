# Kế hoạch đánh giá — Lecture Assistant (từ v2.13)

Xem [kết quả đo 30/12/2026](STABILIZATION.md). Phân biệt ca nháp, ca có bản chép tay và lượt dùng chung đầu ra model. Chỉ chấm WER/CER khi có bản đối chiếu đã duyệt.

Mục tiêu: mọi thay đổi (model, prompt, glossary, truy xuất, kiểm chứng) được so **trước/sau** trên cùng bộ câu hỏi,
cùng chỉ mục, có ghi cấu hình, và chỉ được coi là “tốt hơn” khi có bằng chứng thống kê.

## 1. Ba nhóm chỉ số

| Nhóm | Ý nghĩa | Ví dụ | Tin được tới đâu |
|---|---|---|---|
| **tự động** | code đo, lặp lại được | Recall@k, MRR, citation P/R, MUST/NOT, abstention, độ trễ, RAM/VRAM | chính xác theo định nghĩa; phụ thuộc chất lượng nhãn SOURCE/MUST |
| **LLM chấm** | model kiểm tra chéo (mặc định qwen3.5:9b) | faithfulness, hallucination rate, correctness so với REF | thiên vị của model chấm; **chỉ so tương đối** giữa các lần chạy cùng model chấm |
| **người dùng** | bạn xác nhận | tỉ lệ “Chính xác” trong phản hồi; câu hỏi đã duyệt (`STATUS: verified`) | đáng tin nhất nhưng ít mẫu |

## 2. Định nghĩa

Ký hiệu: với câu hỏi *q*, `hits` = danh sách đoạn trả về (thứ tự), `gold` = các dòng `SOURCE` (tên bài + khoảng thời gian),
một đoạn **khớp** một gold khi tên bài chứa chuỗi gold và khoảng thời gian giao nhau (±2 phút nếu chỉ ghi một mốc,
±30 s nếu ghi khoảng).

| Chỉ số | Công thức | Nhóm |
|---|---|---|
| Recall@k (k = 1, 3, 5, k_run) | số gold được phủ bởi k đoạn đầu / số gold; trung bình trên các câu có gold | tự động |
| MRR | 1 / hạng của đoạn khớp đầu tiên (0 nếu không có) | tự động |
| Citation precision | trong các số [n] câu trả lời trích, tỉ lệ trỏ vào đoạn khớp gold (không trích gì → không tính) | tự động |
| Citation recall | tỉ lệ gold được ít nhất một [n] trỏ tới | tự động |
| MUST | tỉ lệ nhóm MUST có ít nhất một cách viết xuất hiện trong câu trả lời | tự động |
| Answer correctness | câu có đáp án: MUST = 100 %, không vi phạm NOT, không từ chối; câu bẫy: có từ chối | tự động |
| Abstention accuracy | tỉ lệ câu mà “từ chối hay không” đúng với nhãn `NOTFOUND`; tách **abstain_on_trap** và **false_abstention** | tự động |
| Faithfulness | câu khẳng định được xác nhận (`supported`/`SUPPORTED`) / câu khẳng định cần nguồn | LLM chấm |
| Hallucination rate | câu `unsupported/no_citation/off_topic/CONTRADICTED/NOT_FOUND` / câu cần nguồn; thêm tỉ lệ câu trả lời có ≥ 1 câu như vậy | LLM chấm |
| Correctness so với REF | `--judge`: model cục bộ so câu trả lời với đáp án tham chiếu (0 / 0,5 / 1) | LLM chấm |
| Độ trễ P50/P95 | percentile nearest-rank của tổng giây mỗi câu | tự động |
| RAM đỉnh | đỉnh working set của **tiến trình Python** (không gồm Ollama) | tự động |
| VRAM đỉnh | đỉnh `memory.used` của **toàn GPU** theo `nvidia-smi` (gồm mọi chương trình) + VRAM từng model từ `ollama /api/ps` trong `run_config` | tự động |
| Human correct rate | trong câu trả lời được phản hồi, tỉ lệ “Chính xác” (lấy phản hồi cuối mỗi câu) | người dùng |

“Từ chối” (abstained) = có câu “không tìm thấy / không có thông tin / нет информации…” ở 2 câu đầu, hoặc ở bất kỳ đâu khi không trích nguồn.

## 3. Bộ câu hỏi

- File: `data/eval/questions_v2.txt` (tạo bằng `eval.py migrate`, file cũ `questions.txt` giữ nguyên).
- Nhóm (`CAT`): theory, formula, numbers_units, assignment, deadline, lang_vi, lang_ru (tự gắn theo chữ viết),
  multi_lecture, conflicting, no_answer (tự gắn khi `NOTFOUND`), cross_subject.
- **Không tự tạo đáp án chuẩn khi chưa có bằng chứng.** Mọi câu lấy tự động (lịch sử, phản hồi, model cục bộ) có
  `STATUS: pending_review` và **không được chấm** cho tới khi bạn sửa SOURCE/MUST và đổi thành `verified`.
- Tách tập: `SPLIT: dev` (tinh chỉnh) / `test` (chốt). Không ghi thì chia ổn định theo hash của ID (~30 % test) —
  thêm câu mới không làm câu cũ đổi tập.
- Nguồn ứng viên: `eval.py candidates --from history,feedback,lectures` → `data/eval/candidates-*.txt` (file mới mỗi lần).

**Mục tiêu dung lượng** (theo yêu cầu): 50–100 câu đã duyệt, mỗi nhóm ≥ 5 câu, ≥ 15 câu test. Tại thời điểm bàn giao:
xem bảng “Hiện trạng” trong `CHANGELOG.md` v2.13 — con số chỉ tăng khi bạn duyệt.

## 4. Quy trình mỗi lần thay đổi

1. `eval.py run --fast --split dev --tag <tên>` (chỉ truy xuất, nhanh) → tinh chỉnh trên dev.
2. `eval.py run --split dev --tag <tên>` (đủ: trả lời + kiểm tra chéo).
3. Khi đã chọn cấu hình: `eval.py run --split test --tag <tên>-test` **một lần**; so với baseline:
   `eval.py compare <baseline-test> <tên>-test`.
4. `compare` in chênh lệch B − A và khoảng tin cậy bootstrap ghép cặp 95 % (2 000 lần lấy mẫu, theo câu hỏi chung).
   Khoảng chứa 0 → “chưa rõ”.

## 5. Tiêu chí chấp nhận một cấu hình mặc định mới

Tất cả trên **tập test**, so với baseline cùng chỉ mục, cùng bộ câu hỏi:
- Recall@5 **hoặc** MRR tăng, CI 95 % của chênh lệch > 0;
- Hallucination rate không tăng (CI không nằm hoàn toàn > 0) và abstain_on_trap không giảm;
- Độ trễ P95 tăng ≤ 30 % (truy xuất) hoặc ≤ 5 s (trả lời đủ); RAM đỉnh còn chừa ≥ 2 GB so với RAM máy.

Với < 30 câu test, gần như không thay đổi nhỏ nào đạt CI > 0: khi đó **giữ baseline** và ghi kết quả là “chưa đủ bằng chứng”.

## 6. So sánh cấu hình truy xuất (v2.14)

`eval.py ablate --set data/eval/questions_v2.txt --split dev --configs rrf_k20,rrf_norm,no_phrase,dense_only,bm25_only,no_summary,no_expand,parent90,dedup,combined[,rerank]`
(baseline luôn được thêm làm mốc; danh sách đầy đủ ở `app/retrieval.py`, `PRESETS`):
mỗi câu hỏi được dịch + nhúng **một lần**, rồi mọi cấu hình xếp hạng trên cùng truy vấn — so sánh công bằng, không bị
dao động của bước dịch. Kết quả lưu `data/eval/results/<giờ>-ablate.json`.

## 7. Phát hiện nhiệm vụ (v2.15)

- Nhãn thật: trên tab *Nhiệm vụ học tập*, **Xác nhận** = đúng (TP), **Từ chối** = sai (FP), **Thêm nhiệm vụ bị sót** = FN.
- `assignments.py eval` tính Precision/Recall/F1 từ các nhãn đó (chỉ trên các bài bạn đã duyệt xong — đánh dấu “đã duyệt bài”).
- Bộ ca tổng hợp trong `tests/test_assignments.py` đo hành vi trên câu viết sẵn (phủ định, câu hỏi, đổi hạn…) —
  **không** phản ánh hiệu năng trên ghi âm thật.

## 8. Những gì chưa đo được tại thời điểm bàn giao ban đầu

Các ghi chú dưới đây thuộc lần bàn giao trước. Xem [kết quả kiểm tra trên Windows với Ollama và GPU](STABILIZATION.md) để biết phạm vi đã đo sau đó.

- Chưa chạy eval trên máy Windows có Ollama/GPU sau thay đổi (môi trường kiểm thử không có Ollama) → **không có số mới**.
- RAM thật của máy chưa xác minh.
- Reranker chưa có model cục bộ → chưa đo chất lượng/độ trễ.
