# Đánh giá bảo mật & quyền riêng tư — v2.15 Academic Assignment Intelligence

Theo AGENTS.md mục 14 và 16. Phạm vi: `app/assignments.py`, `app/lecture_dates.py`, tab *Nhiệm vụ học tập* và các
route `/api/assignments*` trong `app/app.py`, bước quét trong `job_lectures`.

| Mục | Nội dung |
|---|---|
| Tài sản | `data/assignments/assignments.db` (PRIVATE: câu gốc lời giảng, mô tả, hạn, trạng thái), bản sao lưu `data/assignments/backups/`, tệp xuất `data/assignments/exports/` |
| Biên tin cậy | Trình duyệt (phiên + Host/Origin + JSON) → route nhiệm vụ · mã → đọc `lecture_out/*.segments.jsonl`, `*.meta.json`, `data/lecture_dates.json`, `data/schedule.json` (chỉ đọc) · mã → Ollama 127.0.0.1 **chỉ khi** `scan --llm` |
| Luồng dữ liệu | Bản phiên âm (đọc) → luật tiếng Nga (trong bộ nhớ) → SQLite cục bộ. Xuất MD/ICS chỉ trả về trình duyệt (tải về) hoặc ghi file **mới** (`open(..., "x")`). Không có luồng ra ngoài máy |
| Không làm | Không gửi email, không tạo/đồng bộ sự kiện lịch bên ngoài, không tự đánh dấu hoàn thành, không dùng "hôm nay" để tạo hạn, không sửa/xoá bản phiên âm |
| Quyền | Route mới đều sau `_authorized()`; POST qua cùng chốt Origin/Content-Type/kích thước; mã nhiệm vụ phải khớp `[0-9a-f]{12}`; thao tác trong danh sách cố định; trường sửa trong danh sách cho phép (`EDITABLE`); ngày phải ISO; SQL chỉ dùng tham số `?` |
| Migration (mục 16) | CSDL **mới** (không chuyển dữ liệu cũ). `schema_version` trong bảng `meta`; gặp phiên bản mới hơn → từ chối ghi. Trước MỌI lần ghi: sao lưu bằng SQLite backup API + `PRAGMA integrity_check`; lỗi toàn vẹn → dừng. Giữ 10 bản gần nhất |
| Log | Chỉ số đếm (bài, mới, cập nhật…), không in câu gốc, không in đường dẫn |
| Git | `data/` đã nằm trong `.gitignore` → CSDL, bản sao lưu, tệp xuất không vào Git |

## Rủi ro và giảm thiểu

| Rủi ro | Giảm thiểu | Kiểm thử |
|---|---|---|
| Hạn giả từ "hôm nay" khi xử lý bản ghi cũ | Quy đổi chỉ từ ngày bài giảng; mã không gọi `today()` trong bộ phát hiện | `test_relative_to_lecture_not_today`, `test_no_today_in_detector` |
| Ngày bài sai (tên file ≠ metadata) | Trạng thái `conflict` → không quy đổi, hiện cảnh báo trên tab; khai trong `lecture_dates.json` | `TestLectureDates`, `test_unknown_or_conflicting_lecture_date` |
| “Buổi tới” bị đoán thành ngày | Chỉ đổi khi có `schedule.json` | `test_next_class_needs_schedule` |
| Câu hỏi của sinh viên / việc trong lớp / ví dụ bị coi là nhiệm vụ | Luật loại trừ trước khi phân loại; mọi phát hiện là `pending` | `CORPUS`, `test_in_class_vs_homework` |
| Hai sự kiện trong một câu bị gán nhầm ngày | Tách mệnh đề theo từ khoá sự kiện | `test_one_sentence_two_events_not_mixed` |
| Ghi đè nhiệm vụ bạn đã duyệt | Bản ghi `confirmed/edited/rejected` bị khoá với bộ phát hiện; chỉ thêm sự kiện `new_evidence_not_applied` | `test_scan_conflicts_locking_export` |
| Sửa trường trái phép qua API | `EDITABLE` + kiểm kiểu; `user_status` không sửa trực tiếp được | `test_user_actions_and_eval`, `test_v215_assignments_flow` |
| Truy cập không có phiên / khác Origin | Chốt sẵn có của app | `test_v215_assignments_require_session` |
| ICS chứa nội dung riêng tư | Chỉ tạo khi bạn bấm tải; mặc định chỉ mục đã xác nhận | `test_scan_conflicts_locking_export` |
| Tệp CSDL/sao lưu bị khoá trên Windows (v2.15.3) | Mọi kết nối SQLite đóng tường minh (`contextlib.closing` / `try…finally`), kể cả khi lỗi | `TestSqliteResources` |
| Dữ liệu sai kiểu gây 500 / rơi kết nối (v2.15.3) | Kiểm kiểu trước khi xử lý → 400; `audio_for` so tên chính xác, không dùng làm mẫu glob | `test_v215_invalid_input_never_500`, `test_audio_for_matches_exact_name` |

## Khóa API trong bộ nhớ — phạm vi đảm bảo (v2.15.3)
| Khía cạnh | Thực tế |
|---|---|
| Bản sao lưu bền (đĩa, nhật ký, phản hồi HTTP, tệp tạm) | **Không có** — kiểm bằng `test_rem_key_not_in_any_file`, `test_full`, `test_rem_key_not_leaked_on_transport_error` |
| Bản tạm trong RAM khi so khớp | **Có**: `same_secret()` gọi `encode()` → 2 đối tượng bytes tạm, tồn tại tới khi hàm trả về và bộ gom rác thu hồi |
| Giải phóng tham chiếu | `KeyBinding.forget()` đặt `_key = None` sau một lần so / khi huỷ / hết hạn / lỗi. Chuỗi khóa gốc vẫn ở `os.environ` |
| Xoá trắng bộ nhớ an toàn (zeroization) | **Không làm** — chuỗi/bytes Python bất biến, không xoá trắng được bằng thư viện chuẩn |

## Chưa kiểm được
- Chạy trên ghi âm thật trên Windows (Python 3.12, pymorphy3, glossary thật). Môi trường kiểm thử không có pymorphy3.
- Recall thật: luật chỉ bắt các cách nói có trong danh sách; cách nói lạ sẽ bị sót → cần bạn thêm “nhiệm vụ bị sót” để đo.
- Không tách người nói (không có diarization): `speaker_role` luôn `unknown`.
- Diễn tập khôi phục từ bản sao lưu trên máy thật (đã thử trong kiểm thử với thư mục tạm).

## Quay lui
Tắt quét tự động: `data/settings.json` → `"assignments_auto": false`. Gỡ hẳn: `git revert <commit v2.15>`;
`data/assignments/` là dữ liệu dẫn xuất — có thể để nguyên hoặc tự xoá, không ảnh hưởng dữ liệu gốc.
