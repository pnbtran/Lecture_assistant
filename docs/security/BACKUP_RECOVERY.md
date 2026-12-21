# Sao lưu và phục hồi

> Đã diễn tập bản đầy đủ và gia tăng trên dữ liệu giả. Chưa sao lưu dữ liệu thật. Xem [biên bản P0.3](P0_3_REPORT.md).


Đây là quy trình đề xuất, chưa sao lưu hay khôi phục dữ liệu thật. Chủ máy duyệt kho đích, quyền và lịch. Mục tiêu thử ban đầu là mất tối đa 24 giờ thay đổi (RPO), khôi phục chức năng cốt lõi trong 4 giờ (RTO). Đo thời gian tạo lại chỉ mục riêng.

## Tạo điểm phục hồi

1. Lưu ba bản gồm bản làm việc và hai bản sao trên hai loại phương tiện, một bản ngoại tuyến tách máy. Mã hóa bằng cơ chế hệ điều hành hoặc công cụ được duy trì. Giữ khóa phục hồi riêng. Không dùng Git, cloud, thư mục đồng bộ hoặc runtime chung làm kho.
2. Tách kho lecture và thesis. Chỉ sao lưu lecture trong quy trình này. Ưu tiên nguồn, bản hiệu chỉnh, glossary, cấu hình đã loại bí mật, manifest model, lock và phiên bản mã. Lịch sử chỉ khi có quyền. Bỏ cache tái tạo được, tệp tạm và khóa. Không đưa nội dung hay tên tệp riêng vào biên bản.
3. Đề xuất bản đầy đủ hằng tuần, gia tăng hằng ngày, điểm riêng trước migration hoặc đổi runtime. Giữ 14 bản ngày, 8 bản tuần, 6 bản tháng. Giữ đủ bản nền và toàn bộ chuỗi phụ thuộc. Chỉ luân chuyển bản hết hạn khi chủ máy duyệt và có bản thay thế đã thử.
4. Tạm ngừng tác vụ ghi, chờ commit hoàn tất, ghi mã snapshot, phiên bản schema và manifest SHA-256 bằng thư viện chuẩn vào kho bảo vệ. Nếu có SQLite dùng API backup nhất quán, không chép riêng tệp đang có WAL. Xác minh hash sau sao chép, kiểm tra giải mã và ngắt phương tiện ngoại tuyến.

## Khôi phục và quay lui

1. Khi có sai hash, thiếu nguồn, migration lỗi hoặc kết quả sai phạm vi, dừng ghi. Giữ nguyên hiện trạng và điểm tốt cuối. Xác nhận quyền và khóa trước phục hồi.
2. Chọn bản đầy đủ đã xác minh và các gia tăng theo thứ tự. Khôi phục vào đường dẫn mới cách ly, không ghi đè nguồn. Nếu thiếu mắt xích, chọn chuỗi hoàn chỉnh trước đó và báo khoảng mất dữ liệu.
3. Đối chiếu manifest, số lượng, ACL, mức phân loại và danh sách đã thu hồi. Kiểm tra integrity_check nếu có SQLite. Dựng lại index từ nguồn đúng phiên bản, kiểm tra trích dẫn mẫu, truy cập media và cách ly dự án khi không có mạng.
4. Migration phải có script đảo đã thử hoặc phục hồi snapshot cùng mã và schema tương thích. Giữ riêng thay đổi sau snapshot để đối soát. Chỉ chuyển đường dẫn làm việc sau khi chủ máy duyệt. Nếu kiểm tra thất bại, giữ hệ thống dừng ghi, không tự chuyển sang bản không tin cậy.
5. Mỗi quý và trước migration, diễn tập bằng dữ liệu giả trong vùng riêng. Kiểm tra cả tình huống thiếu bản gia tăng. Ghi mã snapshot, ngày, số lượng khớp, thời gian, khoảng mất, kết quả, người duyệt và việc cần sửa. Diễn tập trên bản thật cần quyền riêng. Không coi backup thành công chỉ vì tác vụ sao chép trả về thành công.
