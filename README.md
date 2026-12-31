# Lecture Assistant

Trợ lý học tập trên Windows cho các môn giảng bằng tiếng Nga. Ứng dụng phiên âm ghi âm, tóm tắt bài, trả lời câu hỏi kèm nguồn và gợi ý nhiệm vụ cần làm.

## Bắt đầu

Cần Python 3.12 trong runtime của dự án, Whisper và các mô hình Ollama đã chuẩn bị trên máy. Trình cài `setup.ps1` đang bị khóa. Nếu thiếu mô hình, kiểm tra môi trường trước khi dùng học liệu riêng.

Trước khi mở lần đầu, kiểm tra thư mục `data/` nằm cạnh `app/`. Với bản cài mới chưa có dữ liệu, tạo thư mục `data/` trống nếu còn thiếu. Nếu trước đây đã có bài giảng mà thư mục biến mất, kiểm tra lại vị trí dự án và bản sao lưu trước khi tiếp tục.

1. Chạy `start_assistant.bat` và dùng tab trình duyệt tự mở. Giao diện chỉ nghe trên máy này tại `127.0.0.1:8765`.
2. Chép ghi âm vào `data/lectures/<môn>/`. Đặt ngày ở đầu tên tệp theo dạng `YYMMDD_<môn>.m4a` để trợ lý tính hạn từ ngày học.
3. Chọn **Xử lý bài giảng mới** nếu chưa bật tự xử lý. Lần đầu sử dụng hoặc sau khi thêm tài liệu, chọn **Cập nhật chỉ mục**.
4. Trong **Hỏi đáp**, chọn môn, đặt câu hỏi rồi mở trích dẫn để đối chiếu văn bản hoặc nghe lại đoạn gốc. Khi lọc theo ngày, bài chưa rõ ngày không được xét và được liệt kê dưới câu trả lời.
5. Trong **Nhiệm vụ học tập**, kiểm tra câu gốc và hạn trước khi xác nhận. Khi ngày ghi âm và tên tệp mâu thuẫn, mở mục **Ngày bài giảng** để xác nhận ngày đúng, rồi chọn **Quét lại bài giảng**.
6. Trong **Ôn tập**, thẻ khái niệm có dấu ⚠ chứa số liệu chưa khớp lời giảng. Đối chiếu đoạn gốc rồi xác nhận hoặc sửa đáp án. Không có cảnh báo không có nghĩa là đáp án đúng. Nút **Tạo tiếp phần còn thiếu** chỉ viết cho phần chưa có thẻ, không đổi thẻ đang có.
7. Trong **Đọc bài giảng**, chọn **chỉ chỗ cần kiểm tra** để nghe lại đoạn có thể mất lời. Bấm **Kiểm tra / sửa** để gõ lại, phiên âm lại riêng đoạn đó, hoặc bỏ câu máy bịa bằng nút **Đoạn này không có lời**. Sau đó chọn **Cập nhật chỉ mục**. Bản máy luôn được giữ.

Đóng cửa sổ chạy ứng dụng để dừng máy chủ web. Nếu phiên trình duyệt hết hạn, khởi động lại ứng dụng.

**Lần đầu sau khi bảo trì.** Sao lưu cả kho học liệu trước khi chạy. Nút xử lý thủ công quét toàn bộ ghi âm và có thể tóm tắt lại tất cả bài cũ thiếu chữ ký. Nên thử một bài trên bản sao trước. Tự xử lý chỉ nhận bài chưa có báo cáo. Sau khi sửa bài hoặc từ điển, cập nhật chỉ mục trước khi hỏi.

## Tài liệu theo môn

| Nội dung | Vị trí |
|---|---|
| PDF, đề bài | `data/papers/<môn>/` |
| Ghi chú và bảng | `data/notes/<môn>/` |
| Ảnh bảng | `data/boards/<môn>/<tên ghi âm không đuôi>/` |
| Thuật ngữ | `data/glossary/<môn>.txt` |
| Câu hỏi ôn thi, mỗi dòng một câu | `data/exam/<môn>.txt` |
| Bài hoặc tài liệu không dùng để trả lời, mỗi dòng một tên (`<bài>` hoặc `<môn>/<bài>`) | `data/exclude.txt` |

Chọn **Tạo bộ ôn thi** để tạo thẻ HTML và tệp TSV. Kiểm tra thủ công chữ nhận dạng từ ảnh, công thức và câu trả lời của mô hình.

## Dữ liệu và quyền riêng tư

- Phiên âm và hỏi đáp mặc định chạy cục bộ. Kiểm tra Ollama đang dùng mô hình nội bộ trước khi xử lý nội dung riêng.
- Giao diện web không có chức năng gửi dữ liệu ra ngoài. Tóm tắt và bản dịch do Ollama tạo trên máy, có thể sai: hãy đối chiếu lời giảng gốc.
- Sao lưu `data/` và `index/` trước khi nâng cấp. Chỉ mục hiện dùng `index/lecture-v2/`. Nếu chỉ có chỉ mục cũ, giữ bản sao và dựng lại chỉ mục mới. Không tự chuyển lịch sử.
- Không đưa ghi âm, bản chép, lịch sử, khóa hoặc bản sao lưu vào Git. Giữ dữ liệu luận văn ngoài dự án này.

## Khi gặp sự cố

| Hiện tượng | Kiểm tra |
|---|---|
| Không lưu được tùy chọn tự xử lý | Kiểm tra thư mục `data/` và quyền ghi. Nếu ứng dụng báo cài đặt hỏng, giữ lại `data/settings.json` và kiểm tra bản sao lưu. Mở lại ứng dụng để xác nhận trạng thái trước khi thêm ghi âm. |
| Có bản chép nhưng thiếu tóm tắt | Kiểm tra Ollama trên `127.0.0.1:11434` và mô hình cục bộ. |
| Không tìm thấy bài vừa thêm | Kiểm tra môn, bỏ bộ lọc ngày rồi cập nhật chỉ mục. |
| Phiên âm lại bằng `--force` cho kết quả kém hơn | Dừng xử lý. Cất bản hiện tại riêng, sao chép đúng cặp segments và meta cùng mốc `.bak-<giờ>` về tên gốc trên bản thử rồi cập nhật chỉ mục. Kiểm tra lại các bản sửa và tóm tắt. |
| Máy tắt giữa bài | Giữ nguyên ghi âm, `.segments.jsonl`, `.resume.json` và `.summary.json.partial`. Chạy lại cùng nguồn, cùng cấu hình, không dùng `--force`. |
| Báo cáo cũ còn nhưng không thấy tóm tắt | Kiểm tra nguồn, bản sửa và từ điển. Tóm tắt không còn khớp sẽ bị bỏ qua khi lập chỉ mục. Bản trước khi thay nằm ở `.summary.json.bak-<mã>`. |
| Chỉ mục đang bị khóa | Đóng tiến trình ghi trùng rồi thử lại. Giữ `index.commit` cùng các tệp tạm để hoàn tất lượt cập nhật. |
| Không xác định được hạn “buổi tới” | Kiểm tra ngày bài và lịch môn trong `data/schedule.json`. |

[Vận hành và phục hồi](docs/STABILIZATION.md) · [Kiến trúc](docs/ARCHITECTURE.md) · [Lịch sử phiên bản](CHANGELOG.md) · [Chính sách bảo mật](docs/security/SECURITY_POLICY.md) · [Sao lưu và phục hồi](docs/security/BACKUP_RECOVERY.md) · [Đánh giá chất lượng](docs/EVALUATION_PLAN.md)
