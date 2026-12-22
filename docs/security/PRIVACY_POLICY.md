# Chính sách riêng tư cá nhân

Chỉ xử lý học liệu được phép để phiên âm, tra cứu, ôn tập và đánh giá theo yêu cầu. Trước nhập, xác nhận quyền ghi âm và sử dụng tài liệu, chọn đúng môn và loại bỏ thông tin định danh không cần thiết trên bản làm việc. Giữ bản gốc bất biến. Không dùng nội dung để huấn luyện, telemetry, đồng bộ cloud hoặc công bố.

## Tóm tắt bài giảng riêng tư bằng Claude

Bạn có thể chọn một bài giảng mà bạn có quyền chia sẻ và duyệt riêng từng yêu cầu gửi văn bản đến Anthropic để tóm tắt. Bản ghi âm ở lại máy. Hãy kiểm tra tên, mã sinh viên, lời trao đổi của người khác và thông tin hạn chế trước khi xác nhận. Nếu chưa rõ quyền chia sẻ, dùng xử lý nội bộ.

Mỗi lần xác nhận chỉ áp dụng cho nội dung vừa xem trong 120 giây. Bạn có thể hủy trước khi gửi hoặc dừng các lượt tiếp theo. Việc hủy không thu hồi dữ liệu đã gửi. Không giả định nhà cung cấp xóa dữ liệu ngay. Kết quả và bản trung gian giữ mức bảo mật của nguồn. Xem [điều kiện gửi và trạng thái triển khai](SECURITY_POLICY.md).

## Quyền và cách ly

- Tài khoản Windows chuẩn. Giới hạn ACL NTFS theo chủ dữ liệu và tiến trình. Xác minh mã hóa ổ bằng cơ chế Windows như BitLocker và giữ khóa phục hồi riêng. Dùng Credential Manager hoặc DPAPI cho bí mật. Không tự viết mật mã, không lưu khóa vào Git, prompt, log hoặc báo cáo. Đây là đề xuất, chưa xác nhận máy đã bật.
- Mặc định chỉ đọc lecture. Cấp phép thesis theo từng lượt, nguồn và loại thao tác. Mọi đối tượng cần project_id, phạm vi và nguồn. Kiểm tra trước truy hồi và trước trả kết quả. Thiếu nhãn thì từ chối.
- Tách thư mục, ACL, khóa cache, chỉ mục, phiên, lịch sử, log, bộ eval và báo cáo. Không đặt học liệu vào runtime chung. Cache phải gắn cả dự án, phiên bản nguồn, model và phạm vi quyền. Phiên kết hợp không ghi vào kho thường, hết quyền phải loại tham chiếu và làm mất hiệu lực cache.
- Chỉ lưu lịch sử khi chọn rõ. Trước xuất cho xem đích, phạm vi và loại dữ liệu. Bỏ EXIF không cần thiết trên bản xuất. Chỉ dùng dữ liệu tổng hợp cho kiểm thử mặc định.

## Rà soát và thu hồi

Chủ dữ liệu có thể kiểm kê theo mã nguồn nội bộ, xem bản dẫn xuất, sửa qua phiên bản mới và thu hồi quyền. Khi thu hồi, ngừng truy hồi ngay, vô hiệu cache, rà lịch sử, bộ đánh giá, báo cáo và đánh dấu không tái nhập khi restore. Áp dụng hạn trong DATA_CLASSIFICATION.md. Chỉ xóa dẫn xuất đã duyệt sau đối chiếu phạm vi, không xóa gốc. Với SSD không cam kết ghi đè từng tệp là xóa an toàn, ưu tiên lưu trữ mã hóa và quy trình hủy khóa được duyệt cho kho biệt lập.

Nếu nghi lộ, dừng tác vụ và đường xuất trong ứng dụng, giữ bằng chứng tối thiểu đã che, xác định loại dữ liệu và khoảng thời gian, báo chủ máy, thu hồi quyền hoặc xoay khóa theo phê duyệt. Chỉ mở lại sau kiểm tra độc lập. Không gửi log thô để nhờ hỗ trợ.

## Claude riêng tư · Cập nhật v2.12.2

Bản xem trước chứa nội dung riêng tư. Tránh ghi màn hình, chia sẻ terminal hoặc bật lưu phiên khi duyệt. CHE chỉ tác động lên yêu cầu hiện tại. Bản phiên âm và kết quả tại index/claude-private giữ mức bảo mật của nguồn. Xem [biên bản kiểm thử](CLAUDE_PRIVATE_REPORT.md).

## Duyệt Claude trên web · v2.12.2

Chỉ mở hộp thoại Claude riêng tư trong phiên web cá nhân. Tên tệp, bản xem trước và kết quả hiện trên màn hình. Không chia sẻ màn hình khi duyệt. Không lưu nội dung Claude vào lịch sử hỏi đáp hoặc bộ nhớ web của tính năng này. Sau khi hủy, các tệp cục bộ đã tạo vẫn ở index/claude-private. Nếu mất mạng sau xác nhận, yêu cầu có thể đã tới Anthropic.

Xem [biên bản web](CLAUDE_WEB_REPORT.md).
