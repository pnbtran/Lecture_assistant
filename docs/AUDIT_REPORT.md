# Báo cáo Audit — Lecture Assistant v2.12

Báo cáo lịch sử v2.12. Xem [đợt bảo trì 30/12/2026](STABILIZATION.md) để đối chiếu phiên bản, dữ liệu và giới hạn hiện tại.

Ngày audit: 21/12/2026 · Phạm vi: toàn bộ `app/*.py`, `setup.ps1`, `*.bat`, `requirements*.txt`, `.gitignore`,
cấu trúc `data/` và `index/` (chỉ đọc số liệu thống kê, không đọc nội dung bài giảng).

**Cách kiểm tra.** Đọc mã; chạy các đoạn Python chỉ-đọc trên máy (môi trường Linux tạm trong ứng dụng Claude, Python 3.10,
**không** có Ollama/GPU/pymorphy3 của máy Windows) để thống kê chỉ mục và thử hàm thuần (`doc_date`, `quote_found`).
Không gọi model, không sửa dữ liệu.

**Quy ước:** **[XN]** = đã xác nhận bằng mã nguồn hoặc phép thử có lặp lại được; **[GT]** = giả thuyết, cần đo.
Không có số benchmark mới nào trong báo cáo này; các số cũ trích từ `CHANGELOG.md` và `data/eval/results/` đều ghi rõ nguồn.

---

## 0. Hiện trạng đo được (21/12/2026)

| Mục | Giá trị | Nguồn |
|---|---|---|
| Bài giảng đã xử lý | 25 (≈ 29,5 giờ audio), 5 môn: динамика 11, стромех 10, Мат 2, физика 2 (+ `bench`) | `*.meta.json` |
| Chỉ mục | 1 311 đoạn: lecture 1 106, summary 193, pdf 12; 52 file; dựng 14/12/2026 | `index/manifest.json` |
| Ghi chú / bảng / ảnh bảng | 0 / 0 / 0 file | `data/notes`, `data/boards` |
| Lịch sử hỏi | 9 dòng | `index/history.jsonl` |
| Bộ chấm điểm | 11 câu (7 динамика bài 27.11, 4 стромех); 2 câu còn `MUST: ???` | `data/eval/questions.txt` |
| Lần chấm gần nhất | 02/12/2026 (trước khi có 11 bài mới) — found@k 0,9; MRR 0,72; must 0,75 | `data/eval/results/20261202-000850-v2.2b.json` |
| RAM máy | **chưa xác minh** — môi trường kiểm tra không đọc được RAM Windows | xem §7 |
| GPU | RTX 5050 8 GB (theo mô tả dự án, chưa đo lại) | — |

---

## 1. Kiến trúc (tóm tắt — chi tiết ở `ARCHITECTURE.md`)

Đơn giản, dễ bảo trì, ít phụ thuộc: một tiến trình `http.server`, dữ liệu là file, model qua Ollama.
Điểm mạnh đáng giữ: phiên âm ghi dần và làm tiếp được; ghi chỉ mục nguyên tử (`index.commit`); bản phiên âm gốc
không bị glossary sửa; trích dẫn được kiểm bằng code; bảo mật web chặt (Host/Origin/CSP).
Điểm yếu cấu trúc: `rag.py` (1 538 dòng) gộp cắt đoạn + chỉ mục + tìm + sinh + kiểm chứng + phân tích đề → khó thử
nghiệm từng phần; không có cấu hình tập trung (biến môi trường rải rác); không có kiểm thử tự động nào.

## 2. Luồng xử lý dữ liệu — vấn đề phát hiện

| ID | Vấn đề | Loại | Bằng chứng |
|---|---|---|---|
| A1 | `doc_date` **không đọc được tên dạng `YYMMDD_…`** (máy ghi âm Samsung): 7/25 bài (`261204_динамика`, `261211_мех1..3`, `261212_динамика`, `261207_Физика`, `261214_физика`) + 4 bài không có ngày trong tên → **11/25 bài không có ngày**, gồm toàn bộ bài tháng 12. Hệ quả: nguồn không có ngày trong prompt, “bài gần nhất / buổi tới” sai | [XN] | chạy `rag.doc_date` trên 27 tên tài liệu |
| A2 | Ngày trong tên file và `recorded_at` (metadata m4a) **mâu thuẫn** ở 3 bài: `11. 11 динамика`, `11.11 мех`, `11.11 HD BT мех` (tên 11.11, metadata 13.11). Không xác định được bên nào đúng | [XN] | so `doc_date` với `meta.recorded_at` |
| A3 | Bài trùng `09.10 лк Динамика` và `09.10 лк Динамика (1)` (từ vựng trùng 97 %, cùng giờ ghi) **đều nằm trong chỉ mục** → nguồn trích lặp; `warn_duplicates` chỉ in cảnh báo | [XN] | Jaccard từ vựng giữa các bài |
| A4 | `recorded_at` lưu theo UTC; ngày suy từ UTC có thể lệch ngày với giờ địa phương khi học tối muộn | [XN] mã · [GT] tác động | `audio_recorded_at` |
| A5 | `lecture_tool.py --force` **xoá `.segments.jsonl` (bản phiên âm gốc)** trước khi phiên âm lại; nếu lần chạy mới lỗi thì mất bản cũ | [XN] | `transcribe()` dòng 240–242 |
| A6 | Mã đoạn `id` phụ thuộc vị trí (`len(chunks)` lúc tạo) → đổi khi dựng lại chỉ mục; không dùng được làm khoá bền (eval dùng tên bài + phút nên không bị ảnh hưởng) | [XN] | `cmd_index` dòng 511 |

## 3. Nguyên nhân tiềm năng gây hallucination

| ID | Nguyên nhân | Loại | Ghi chú |
|---|---|---|---|
| H1 | Prompt trả lời có **“Today is {hôm nay}”**; với nguồn thiếu ngày (A1) model chỉ còn mốc “hôm nay” để hiểu “tuần sau”, “к следующему занятию” → **deadline suy diễn sai** | [XN] cơ chế · [GT] tần suất | `ANSWER_PROMPT` |
| H2 | **Bản tóm tắt do LLM viết** (193 đoạn, gồm 12 đoạn “Thông báo của giảng viên”) được tìm và **trích dẫn như nguồn**; kiểm tra chéo có thể “xác nhận” câu trả lời bằng chính bản tóm tắt → **xác nhận vòng tròn** | [XN] | `chunks_from_summary`, `verify` dùng mọi `hits` |
| H3 | `quote_found` với câu trích **tiếng Việt** quá dễ dãi: (1) tách từ bằng `[А-Яа-яЁёA-Za-z]+` làm chữ có dấu vỡ thành mảnh 1–2 ký tự; (2) chốt “từ thiếu” chỉ xét từ ≥ 4 chữ nên gần như không áp dụng cho âm tiết tiếng Việt; (3) điều kiện `phủ từ ≥ 95 % và chuỗi liên tiếp ≥ 3` cho phép đảo/ghép từ. Thử: quote «mô men tại gối bằng không» với nguồn «mô men tại gối đạt cực đại, lực cắt bằng không» → **True**. *Đính chính 21/12: bản đầu báo cáo chỉ nêu nguyên nhân (1); riêng sửa (1) chưa đủ — v2.14 sửa cả (1) và đòi câu trích tiếng Việt gần nguyên văn.* | [XN] | `tests/test_query_verification.py::test_vietnamese_quote_changed_meaning_rejected` |
| H4 | **Tự kiểm tra**: model kiểm tra = model trả lời (`qwen3.5:9b`) — thiên vị xác nhận | [XN] cấu hình · [GT] mức độ | README đã ghi nhận |
| H5 | Một câu trích có thật **không chứng minh toàn bộ câu** (số liệu, điều kiện, chiều) — code chỉ kiểm sự tồn tại của quote, không kiểm số/ký hiệu trong câu trả lời | [XN] | `verify` |
| H6 | Ghép đoạn liền sau cho 4 đoạn đầu (comment ghi “3”) mở rộng ngữ cảnh nhưng có thể kéo nội dung chủ đề khác vào | [XN] mã · [GT] tác động | `search` dòng 855 |
| H7 | Không lọc theo môn khi người dùng để “tất cả các môn” → khái niệm giữa môn bị trộn (UI chỉ cảnh báo sau khi trả lời) | [XN] | README §9, `render()` |
| H8 | Glossary sửa “gần giống” (cutoff 0,8, từ ≥ 5 chữ không có trong từ điển pymorphy3) có thể **sửa nhầm thuật ngữ đúng nhưng hiếm** | [GT] | đo bằng `.corrections.tsv` |
| H9 | Tóm tắt map-reduce: model được dặn “silently correct obvious errors” → lỗi sửa thầm không để lại dấu vết | [XN] prompt · [GT] tần suất | `MAP_PROMPT` |

## 4. Retrieval & citation

| ID | Nhận định | Loại |
|---|---|---|
| R1 | Đã dùng **RRF (k = 60)** từ v2.4: dense theo từng truy vấn + BM25 theo từng truy vấn + danh sách cụm từ ×2. “Thử RRF” trong yêu cầu v2.14 thực chất là **tinh chỉnh RRF hiện có** (k, trọng số, độ sâu) | [XN] |
| R2 | Số danh sách dense/BM25 tăng theo số truy vấn (1 hoặc 3) → câu tiếng Nga (1 truy vấn) và câu tiếng Việt (3 truy vấn) có thang điểm RRF khác nhau | [XN] |
| R3 | Không có reranker; không có lọc theo ngày/loại nguồn/khoảng thời gian | [XN] |
| R4 | Eval chỉ đo found@k và MRR ở **k = 8**, không có Recall@1/3/5, không có citation precision/recall | [XN] |
| R5 | 11 câu eval, 9/11 cùng 2 bài; chênh lệch 1 câu = 9 điểm % → **không đủ để kết luận** một thay đổi tốt hơn | [XN] |
| R6 | Chất lượng dense với câu tiếng Việt phụ thuộc bước dịch của Qwen (nhiệt độ 0,2, không cache) → eval không hoàn toàn lặp lại được | [XN] mã · [GT] độ dao động |

## 5. Xử lý thuật ngữ tiếng Nga

- [XN] Hai lớp: glossary cố định (`sai => đúng`, `*` giữ đuôi) + sửa gần giống theo mọi dạng biến cách (pymorphy3 lexeme). Có nhật ký `.corrections.tsv`. Gợi ý glossary tự động (`terms.py`).
- [XN] BM25 lemma hoá tiếng Nga; cụm 2 từ giúp phân biệt «матрица масс» / «матрица жёсткости».
- [XN] Glossary hiện rất mỏng: `_chung` 2 dòng, `динамика` 18, `стромех` 6; `Мат`, `физика` chưa có file glossary (chỉ có `.goi_y`).
- [GT] Từ viết tắt Latin/ký hiệu (EI, ω, N, Q, M) và công thức trong lời nói hầu như không được chuẩn hoá.
- [XN] Không có từ điển song ngữ RU–VI có kiểm chứng; nghĩa tiếng Việt do LLM sinh mỗi lần.

## 6. Hiệu năng — điểm nghẽn

| Thành phần | Nhận định | Loại |
|---|---|---|
| GPU | Whisper large-v3 fp16 và qwen3.5:9b không cùng vừa 8 GB → tuần tự, có giải phóng VRAM | [XN] mã |
| GPU | Câu hỏi = 1 lần dịch + 1 lần trả lời + ⌈số câu/4⌉ lần kiểm tra trên cùng model → ~15–18 s/câu theo eval 01–02/12 | số cũ trong `data/eval/results` |
| CPU | bge-m3 nhúng truy vấn trên CPU (cố ý); BM25 + cụm từ tính bằng vòng Python trên mọi đoạn — với 1 311 đoạn không đáng kể; `phrase_scores` là O(số cặp × số đoạn) mỗi câu | [XN] mã · [GT] ở 10× dữ liệu |
| RAM | Chỉ mục 5,4 MB (`emb.npy`) — không phải điểm nghẽn | [XN] |
| I/O | `audio_for`/`boards_for` gọi `rglob` trên `lecture_out` và `lectures` cho **mỗi nguồn mỗi câu trả lời** | [XN] mã · [GT] độ trễ |
| I/O | `/api/status` (mỗi 3 s) duyệt toàn bộ đoạn và gọi `doc_date` 2 lần/tài liệu | [XN] mã |

## 7. Tài nguyên — RAM chưa kiểm được

Môi trường audit không đọc được RAM của Windows. Trước khi bật reranker hoặc đổi model, chạy trong PowerShell:
```powershell
Get-CimInstance Win32_ComputerSystem | Select-Object @{n='RAM_GB';e={[math]::Round($_.TotalPhysicalMemory/1GB,1)}}
nvidia-smi --query-gpu=name,memory.total,memory.used --format=csv
& "D:\research_assistant\Ollama\ollama.exe" ps
```
README nhắc “khi nâng RAM lên 32 GB” → RAM hiện tại có thể < 32 GB, nhưng **chưa xác minh**. Mọi đề xuất model trong
`ROADMAP.md` đều có điều kiện RAM/VRAM tối thiểu và phải đo lại.

## 8. Cập nhật chỉ mục, cache, dữ liệu trùng

- [XN] Cập nhật tăng dần theo `size-mtime` (+ hash glossary của môn cho bài giảng); đổi `RAG_EMBED_MODEL` → dựng lại.
- [XN] Đổi **prompt tóm tắt** hoặc **cách cắt đoạn** không làm chỉ mục cũ hết hạn (không có version cho chunker).
- [XN] Cache BM25 ghi không nguyên tử (`write_text`) — lỗi đọc được bắt và dựng lại, nên chỉ tốn thời gian.
- [XN] **Đọc chỉ mục luận văn có thể ghi vào nó**: `search_thesis_index → load_index_cached → load_index → _finish_index_commit`
  sẽ `os.replace` file trong `thesis_assistant/index` nếu ở đó còn `index.commit`. Hiếm, nhưng trái với cam kết “chỉ đọc”.
- [XN] Bài trùng (A3) không bị loại khỏi chỉ mục.

## 9. Xử lý lỗi và phục hồi

| Có | Thiếu |
|---|---|
| Phiên âm làm tiếp từ đoạn cuối; `meta.json` là dấu “xong” | Không có hàng đợi việc bền vững: tắt app giữa job thì job mất (phiên âm vẫn làm tiếp được lần sau) |
| Tóm tắt lưu từng phần, làm tiếp được; LLM tóm tắt thử lại 3 lần | `rag.ollama_generate` không thử lại; lỗi mạng cục bộ → câu hỏi lỗi |
| Chỉ mục ghi nguyên tử | `--force` xoá bản gốc (A5) |
| Một bài lỗi không dừng cả loạt | Nhật ký job trên web chỉ bắt `stdout`; `lecture_tool.log` ghi `stderr` → **tiến độ phiên âm không hiện trên web** [XN] |
| Khoá `.auto.lock` tránh chạy chồng (hết hạn 4 h) | Không có nhật ký lỗi lưu file (chỉ màn hình) |

## 10. Quyền riêng tư & an toàn — điểm cần lưu ý (không thay đổi trong đợt này)

- [XN] `lecture_tool.py --llm auto` **ưu tiên Claude/Gemini nếu có biến `ANTHROPIC_API_KEY`/`GEMINI_API_KEY`** → bản phiên âm có thể bị gửi ra ngoài khi chạy dòng lệnh mặc định. Web và `phien_am.bat` dùng `--llm ollama` nên không bị.
- [XN] `exam.py` tạo trang HTML tải **KaTeX từ cdn.jsdelivr.net** (không SRI) — trái nguyên tắc offline-first; nội dung không bị gửi đi nhưng trình duyệt chạy mã bên ngoài trên trang có nội dung ôn thi.
- [XN] `security_check.py` gửi tên + phiên bản gói tới pypi.org, api.github.com, endoflife.date (đã ghi rõ trong file).
- [XN] `phien_am.bat` không đặt `OLLAMA_HOST=127.0.0.1:11434` như các file .bat khác (Ollama mặc định vẫn nghe 127.0.0.1).

## 11. Tổng hợp mức ưu tiên

| Ưu tiên | ID | Xử lý ở |
|---|---|---|
| Cao | A1, A2, H1 (ngày bài & deadline) | v2.14 (A1 + bộ lọc ngày), v2.15 (`lecture_dates.py`, không dùng “hôm nay” để quy đổi hạn) |
| Cao | R4, R5, eval thiếu cấu hình | v2.13 |
| Cao | H2, H3, H5 (kiểm chứng) | v2.14 (`verification.py`) |
| Trung bình | A3, A5 | v2.16 (đề xuất, chưa làm) |
| Đã xử lý | thesis-index ghi | v2.12.1–2.12.2 (Codex): tìm liên dự án bị tắt (`PermissionError`) |
| Trung bình | `--llm auto` gửi ra ngoài, KaTeX CDN | v2.16 (cần bạn quyết định vì đổi hành vi mặc định) |
| Thấp | I/O `rglob`, log stderr, BM25 cache | v2.16 |
