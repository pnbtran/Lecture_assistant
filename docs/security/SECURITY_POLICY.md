# Chính sách bảo mật Lecture Assistant · v2.12.2

Áp dụng cho CLI, BAT, web, tác vụ nền và công cụ bảo trì. OFFLINE là mặc định. Chính sách này cho phép ngoại lệ Claude có điều kiện. Việc sửa chính sách không cấp quyền gửi cho bất kỳ yêu cầu cụ thể nào.

## Mạng và phê duyệt

| Chế độ | Được phép | Khi thiếu điều kiện |
|---|---|---|
| OFFLINE mặc định | Web 127.0.0.1 trên cổng đã duyệt (mặc định 8765), Ollama 127.0.0.1:11434 với model local, tệp và cache đúng dự án | Dừng tác vụ phụ thuộc, giữ bản gốc, không chuyển cloud |
| MAINTENANCE | Chủ máy duyệt từng đích, phiên bản, digest, thời hạn và thao tác trên môi trường thử không có học liệu | Hủy nếu thiếu chữ ký hoặc hash tin cậy, không tự nâng cấp |
| ONLINE | Một yêu cầu đã duyệt cho dữ liệu PUBLIC được phép chia sẻ, dữ liệu giả lập hoặc văn bản bài giảng riêng tư theo ngoại lệ bên dưới | Không có quyền, hủy, lỗi hoặc hết hạn đều về OFFLINE |

Không lưu quyền qua lần khởi động. Có API key không phải đồng ý. ONLINE không cấp quyền chung cho dữ liệu cá nhân. Ghi cục bộ thời điểm, mã tác vụ ngẫu nhiên, đích đã chuẩn hóa, loại dữ liệu, lý do, hạn và kết quả. Không lưu URL kèm query, header bí mật, prompt hoặc nội dung.

### Ngoại lệ Claude API cho bài giảng riêng tư

1. Người dùng chủ động chọn một bài giảng và yêu cầu Claude tóm tắt. Chỉ dùng nội dung người dùng có quyền chia sẻ với Anthropic. Nếu chưa rõ quyền, giữ OFFLINE. Không dùng ngoại lệ này cho hỏi đáp RAG, lập chỉ mục, đánh giá, huấn luyện hay đồng bộ.
2. Phiên âm tại máy. Chỉ đưa phần văn bản cần thiết của bài đã chọn vào yêu cầu, gồm đoạn phiên âm hoặc bản tóm tắt trung gian của chính bài đó. Cho phép loại bỏ thông tin nhận dạng và nội dung ngoài phạm vi trước khi duyệt. Không đính kèm audio, ảnh, đường dẫn, tên tệp, lịch sử, dữ liệu luận văn, tài liệu khác, embedding hoặc khóa trong prompt.
3. Trước khi kết nối, hiển thị rõ Anthropic, đích HTTPS, model, mục đích, phân loại và toàn bộ nội dung yêu cầu gồm chỉ dẫn cùng văn bản. Thông báo dữ liệu sẽ rời máy và có thể phát sinh phí. Mặc định là hủy. Chỉ chấp nhận thao tác xác nhận chủ động của người dùng trong 120 giây. Không xem đồng ý với chính sách, chọn tệp hoặc chọn Claude là xác nhận gửi.
4. Ràng buộc xác nhận với đúng nội dung, đích, model và mục đích đã xem. Quyền dùng một lần cho một POST. Mỗi đoạn, bước tổng hợp, yêu cầu sửa hoặc lần gửi lại cần xác nhận mới. Bất kỳ thay đổi nào đều hủy quyền cũ. Không xếp hàng gửi sau, tự thử lại, chuyển hướng, dùng proxy môi trường hoặc đổi nhà cung cấp.
5. Từ chối khi không thể kiểm tra quyền, xác thực TLS, hiển thị đầy đủ hoặc ghi nhận quyết định an toàn. Hủy, im lặng, hết hạn và lỗi đều kết thúc lượt. Sau khi hoàn tất hoặc dừng, trở về OFFLINE. Auto, watcher, lịch chạy và xử lý hàng loạt không được tự gọi cloud. Khi Ollama lỗi hoặc thiếu model, không chuyển sang Claude.
6. Chỉ ứng dụng được gửi qua HTTPS tới https://api.anthropic.com/v1/messages. Khóa xác thực chỉ nằm trong header tương ứng. Xem đầu ra như dữ liệu không tin cậy. Giữ kết quả riêng tư trong vùng Lecture Assistant, không chuyển vào kho công khai. Áp dụng quy tắc nhật ký tối thiểu ở trên.

**Trạng thái triển khai** — CLI và web hỗ trợ duyệt thủ công từng yêu cầu tóm tắt một bài trong data/lectures. Auto, watcher, RAG và tác vụ nền không được chọn Claude. Web chỉ dùng phiên loopback đã xác thực. Trình duyệt gọi API nội bộ, không giữ khóa Anthropic. Máy chủ kiểm tra phiên, Origin, mã một lần, dấu SHA-256 của bản xem trước và hạn ngắn hơn giữa 120 giây và thời gian còn lại của phiên. Không nhận prompt, đích hoặc model thay thế trong bước xác nhận. Xem [biên bản web](CLAUDE_WEB_REPORT.md).

### Danh mục kết nối cần kiểm soát

- Phiên âm, OCR, RAG, tóm tắt và ôn thi có thể chạy nội bộ khi đủ model, gói và tài nguyên. Kiểm tra cả tiến trình Ollama, không suy ra offline chỉ từ địa chỉ API local. Xác nhận cloud tắt, chặn model từ xa, proxy, redirect và telemetry. Không tải URL tìm thấy trong tài liệu.
- Claude API chỉ được nhận bài giảng riêng tư theo ngoại lệ trên. Gemini và các dịch vụ khác không được nhận nội dung này.
- setup.ps1 dùng ollama.com, kho model Ollama và nguồn pip theo cấu hình. Whisper có thể cần kho model khi cache thiếu. security_check.py dùng api.github.com, endoflife.date và pypi.org, gồm tên và phiên bản gói. Chỉ dùng khi bảo trì được duyệt. Kiểm tra cả nguồn chuyển hướng, không cho phép wildcard.
- HTML ôn thi hiện tham chiếu cdn.jsdelivr.net. Loại bỏ phụ thuộc khi mở ngoại tuyến. Trang web chính có CSP self nhưng còn unsafe-inline (app/app.py:42–44). Tách script, bỏ inline hoặc dùng nonce, kiểm thử cả trang xuất độc lập.

## Kiểm soát thực thi

1. Kiểm Host, Origin, Fetch Metadata và kiểu nội dung. Không bật CORS rộng. Phiên cục bộ ngắn hạn, chống CSRF, kiểm quyền mỗi API, không lưu cache nội dung riêng. Không mở LAN, không thay firewall.
2. Chuẩn hóa đường dẫn tuyệt đối trước đọc và ghi. Từ chối UNC, liên kết hoặc junction vượt thư mục cho phép. Tách vùng nguồn chỉ đọc, vùng xuất và thư mục tạm riêng từng việc. Kiểm tra cả đường dẫn do manifest và biến môi trường cung cấp.
3. Đối chiếu đuôi, chữ ký và cấu trúc. PDF chỉ trích chữ, bảng chỉ lấy giá trị, không tính công thức, không macro, script, liên kết ngoài hoặc đối tượng nhúng. Chặn Word và định dạng chưa có bộ đọc được duyệt. Không mở Office tự động.
4. Mốc thử ban đầu cho mỗi tài liệu là 50 MiB, 500 trang, 200 MiB sau giải nén, 25 megapixel mỗi ảnh, 120 giây và 1 GiB RAM cho worker phân tích CPU. Đo lại trước áp dụng. Audio và suy luận GPU có ngân sách riêng theo thời lượng và VRAM, xử lý từng đoạn, giới hạn song song và cho hủy. Worker không mạng, quyền đọc một nguồn, chỉ ghi vùng tạm. Lỗi thì dọn dẫn xuất tạm đúng tác vụ, giữ nguyên nguồn.
5. HTML và Markdown mặc định là văn bản. Không HTML thô, ảnh ngoài hay URL tự mở. Dùng textContent hoặc bộ lọc được duy trì, kiểm tra giao thức liên kết và vô hiệu công thức khi xuất bảng. Không thực thi đầu ra LLM. Xem THREAT_MODEL.md.
6. Gói mới cần rà nguồn chính thức, người duy trì, giấy phép, phụ thuộc bắc cầu, mã chạy lúc cài, cảnh báo đã biết và chi phí tài nguyên. Khóa phiên bản và hash theo nền tảng, xác minh chữ ký trình cài trước chạy. Model cần nguồn, revision, digest độc lập, định dạng an toàn, thử offline, không trust_remote_code. Không thay runtime chung trong đợt này.
7. Chỉ đưa mã và fixture giả vào Git. Nếu có CI, mặc định contents read, ghim action theo commit, không cấp bí mật cho PR, không dùng máy có dữ liệu thật làm runner. Đánh giá CodeQL Python trên mã được phép trước khi bật. Không tự push hoặc merge.
