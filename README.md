# Lecture Assistant

Trợ lý học tập trên Windows cho các môn giảng bằng tiếng Nga. Ứng dụng phiên âm ghi âm, tóm tắt bài, trả lời câu hỏi kèm nguồn và gợi ý nhiệm vụ cần làm.

## Bắt đầu

Cần Python 3.12 trong runtime của dự án, Whisper và các mô hình Ollama đã chuẩn bị trên máy. Trình cài `setup.ps1` đang bị khóa. Nếu thiếu mô hình, kiểm tra môi trường trước khi dùng học liệu riêng.

1. Chạy `start_assistant.bat` và dùng tab trình duyệt tự mở. Giao diện chỉ nghe trên máy này tại `127.0.0.1:8765`.
2. Chép ghi âm vào `data/lectures/<môn>/`. Đặt ngày ở đầu tên tệp theo dạng `YYMMDD_<môn>.m4a` để trợ lý tính hạn từ ngày học.
3. Chọn **Xử lý bài giảng mới** nếu chưa bật tự xử lý. Lần đầu sử dụng hoặc sau khi thêm tài liệu, chọn **Cập nhật chỉ mục**.
4. Trong **Hỏi đáp**, chọn môn, đặt câu hỏi rồi mở trích dẫn để đối chiếu văn bản hoặc nghe lại đoạn gốc. Khi lọc theo ngày, tài liệu thiếu ngày sẽ bị loại.
5. Trong **Nhiệm vụ học tập**, kiểm tra câu gốc và hạn trước khi xác nhận. Khi ngày ghi âm và tên tệp mâu thuẫn, khai ngày đúng trong `data/lecture_dates.json`.

Đóng cửa sổ chạy ứng dụng để dừng máy chủ web. Nếu phiên trình duyệt hết hạn, khởi động lại ứng dụng.

## Tài liệu theo môn

| Nội dung | Vị trí |
|---|---|
| PDF, đề bài | `data/papers/<môn>/` |
| Ghi chú và bảng | `data/notes/<môn>/` |
| Ảnh bảng | `data/boards/<môn>/<tên ghi âm không đuôi>/` |
| Thuật ngữ | `data/glossary/<môn>.txt` |
| Câu hỏi ôn thi, mỗi dòng một câu | `data/exam/<môn>.txt` |

Chọn **Tạo bộ ôn thi** để tạo thẻ HTML và tệp TSV. Kiểm tra thủ công chữ nhận dạng từ ảnh, công thức và câu trả lời của mô hình.

## Dữ liệu và quyền riêng tư

- Phiên âm và hỏi đáp mặc định chạy cục bộ. Kiểm tra Ollama đang dùng mô hình nội bộ trước khi xử lý nội dung riêng.
- **Tóm tắt bằng Claude** là tùy chọn có thể tính phí. Chỉ chọn bài bạn được phép chia sẻ. Đọc và che thông tin riêng trong bản xem trước. Mỗi lần gửi văn bản cần xác nhận riêng trong 120 giây. Hủy nếu chưa chắc chắn.
- Sao lưu `data/` và `index/` trước khi nâng cấp. Chỉ mục hiện dùng `index/lecture-v2/`. Nếu chỉ có chỉ mục cũ, giữ bản sao và dựng lại chỉ mục mới. Không tự chuyển lịch sử.
- Không đưa ghi âm, bản chép, lịch sử, khóa hoặc bản sao lưu vào Git. Giữ dữ liệu luận văn ngoài dự án này.

## Khi gặp sự cố

| Hiện tượng | Kiểm tra |
|---|---|
| Có bản chép nhưng thiếu tóm tắt | Kiểm tra Ollama trên `127.0.0.1:11434` và mô hình cục bộ. |
| Không tìm thấy bài vừa thêm | Kiểm tra môn, bỏ bộ lọc ngày rồi cập nhật chỉ mục. |
| Không xác định được hạn “buổi tới” | Kiểm tra ngày bài và lịch môn trong `data/schedule.json`. |

[Lịch sử phiên bản](CHANGELOG.md) · [Chính sách bảo mật](docs/security/SECURITY_POLICY.md) · [Sao lưu và phục hồi](docs/security/BACKUP_RECOVERY.md) · [Đánh giá chất lượng](docs/EVALUATION_PLAN.md)
