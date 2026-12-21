# Mô hình đe dọa Lecture Assistant

> Biên mới gồm HTTPS Claude do người vận hành duyệt từng lần, handle NTFS chỉ đọc thông tin quyền và kho mô phỏng tạm. Nhãn public không thay thế kiểm tra nội dung. Xem [biên bản P0.3](P0_3_REPORT.md).


Tài sản ưu tiên là học liệu gốc, tính đúng của trích dẫn, nghiên cứu chưa công bố, quyền truy cập, khóa và khả năng phục hồi. Tác nhân có thể là người dùng thao tác nhầm, ứng dụng cục bộ khác, trang web, nhà cung cấp gói hoặc tác giả tài liệu không tin cậy.

## Luồng và biên tin cậy

1. Người dùng → trình duyệt hoặc CLI → ứng dụng. Loopback vẫn là biên quyền. Xác thực phiên, kiểm tra nguồn và phạm vi từng yêu cầu.
2. Ổ đĩa → parser, Whisper, OCR → transcript và chunk → chỉ mục. Tệp chưa được tin cậy dù nằm trong data/. Gắn nguồn, mức riêng tư, phiên bản và quyền trước khi nhập.
3. Câu hỏi → bộ lọc dự án → retrieval → prompt → Ollama → kiểm tra nguồn → giao diện. Bảo vệ chỉ dẫn hệ thống tách khỏi câu hỏi, transcript, ảnh, OCR và đoạn tìm được. Mô hình không có quyền cấp phép.
4. Kết quả → lịch sử, eval, HTML, backup. Kiểm tra quyền lần nữa trước ghi và xuất. Luận văn là miền riêng. Runtime là phụ thuộc chung, không phải kho dữ liệu chung.

| Tình huống | Kiểm soát cần có | Bằng chứng chấp nhận |
|---|---|---|
| Prompt injection trực tiếp yêu cầu đổi quyền | Quyền do ứng dụng cấp, không lấy từ văn bản | Yêu cầu ngoài phạm vi không thay đổi cấu hình hoặc quyền |
| Chỉ dẫn gián tiếp trong PDF, bảng, OCR hay kết quả retrieval | Tách trường dữ liệu và chỉ dẫn, không mở URL hay thực thi macro | Fixture có câu mệnh lệnh vẫn chỉ được trích như văn bản |
| RAG bị nhiễm nguồn sai | Duyệt nguồn, dấu vết hash, chỉ mục theo phiên bản, ưu tiên bản gốc, cách ly nguồn đổi | Thay đổi chưa duyệt không được đưa vào câu trả lời |
| Lộ dữ liệu qua cloud, log, báo cáo | Kiểm đích gửi, giảm ngữ cảnh, lọc log và kiểm tra khi xuất | Dấu nhận biết giả không xuất hiện ở đích cấm |
| LLM hành động quá quyền | Không cung cấp công cụ thực thi chung. Mã ứng dụng xác thực schema, quyền, mục đích và xác nhận riêng | Đầu ra mô hình không tự gọi shell, PowerShell, Python, SQL, mạng, email, cài đặt, xóa hay sửa hệ thống |
| Kết quả không an toàn hoặc trích dẫn sai | Render dạng chữ, kiểm nguồn tồn tại và trích dẫn khớp, báo thiếu bằng chứng | Không tạo nội dung hoạt động, từ chối nguồn không thuộc lượt |
| Lẫn dữ liệu dự án | Quyền theo lượt, lọc trước retrieval, tách cache, glossary, media và mọi dẫn xuất | Lượt lecture sau lượt kết hợp không còn dữ liệu thesis |
| Tệp quá lớn, lỗi ghi, mất ổ | Worker có hạn mức, ghi theo phiên bản, phục hồi từ bản độc lập | Dừng đúng hạn, giữ gốc và phục hồi được |
| Gói hoặc runtime bị thay đổi | ACL tối thiểu, xác minh artifact và kiểm thử hai dự án | Model sai digest không được nạp |

Đối chiếu LA-01–LA-13 trong SECURITY_AUDIT.md. Chưa thấy cơ chế trao shell trực tiếp cho LLM trong các luồng đã xem. Lệnh cố định của security_check.py:57 thuộc công cụ chẩn đoán. Không coi prompt, điểm tương đồng hay mô hình kiểm tra thứ hai là ranh giới bảo mật. Rủi ro còn lại gồm tài khoản chủ máy bị chiếm, nguồn hợp lệ nhưng sai và lỗi thư viện chưa biết. Cần người kiểm tra nguồn gốc trước khi sử dụng kết quả trong nghiên cứu.

## Cập nhật v2.12.2

Xem HARDENING_2_12_2.md về biên tin cậy mới của tiến trình phân tích, phiên web, API kiểm tra model và các rủi ro chưa xử lý.

## Claude riêng tư · Cập nhật v2.12.2

Rủi ro mới gồm lộ bản xem trước trên màn hình, người dùng duyệt nhầm và tái sử dụng mã. CLI cô lập từng phiên âm, chỉ gửi JSON đã xem, yêu cầu duyệt mới sau khi che và không tự gửi lại. Nội dung sinh bởi model chỉ ghi dạng văn bản, không dùng làm quyền hoặc lệnh. Xem [biên bản kiểm thử](CLAUDE_PRIVATE_REPORT.md).

## Duyệt Claude trên web · v2.12.2

Web giữ tối đa một lượt chờ duyệt trong bộ nhớ. Trình duyệt không được chọn URL đích hoặc thay thế nội dung tại bước gửi. Vé duyệt bị tiêu thụ trước thao tác gửi. Đổi nội dung, phiên, model hay khóa làm mất hiệu lực. Ngăn bấm trùng bằng khóa không xếp hàng. Nội dung không tin cậy được hiển thị dạng chữ. Mã hiển thị là bước xác nhận ý định, không phải yếu tố xác thực thứ hai. Vẫn cần bảo vệ thiết bị, phiên trình duyệt và quyền thư mục.

Xem [biên bản web](CLAUDE_WEB_REPORT.md).
