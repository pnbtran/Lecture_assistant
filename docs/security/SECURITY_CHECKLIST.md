# Checklist phát hành và kiểm tra định kỳ

Sao chép cho từng thay đổi. Ghi phiên bản, mã thay đổi, người thực hiện, người kiểm tra độc lập, ngày, môi trường, mã bằng chứng đã lọc và kết quả từng mục. Mục trống là chưa thử. Chỉ đánh dấu đạt khi có bằng chứng. Nếu bỏ qua, ghi lý do, rủi ro, người phụ trách và lịch thử lại.

## Trước khi sửa

- [ ] Xác định module, tài sản, quyền, kết nối, dự án liên quan và điểm quay lui. Có phê duyệt riêng nếu chạm runtime.
- [ ] Tạo fixture giả riêng cho lecture và thesis, chụp mốc hash, thời gian, RAM/VRAM và dung lượng. Không dùng tài liệu thật.
- [ ] Kiểm tra snapshot và diễn tập rollback trước migration. Xác định phiên bản schema tương thích.

## Kiểm tra độc lập trước phát hành

- [ ] Chức năng và hồi quy. Chạy CLI, BAT, UI, watcher, phiên âm, OCR, lập chỉ mục, hỏi đáp, trích dẫn và xuất ôn tập. So với mốc trước. Hash nguồn giữ nguyên.
- [ ] LA-01/02/07/10. Dùng mock và môi trường cách ly không Internet, kiểm tra khóa giả, cache trống, proxy, redirect, model cloud và trang HTML. Không có kết nối ngoài trong OFFLINE. Hết quyền trở về OFFLINE.
- [ ] Claude riêng tư, dùng fixture giả và HTTP mô phỏng. Không có kết nối trước xác nhận, khi hủy, quá 120 giây, thiếu quyền, sửa nội dung, đổi model hoặc đích. Mỗi lượt duyệt chỉ gửi đúng một POST khớp bản xem trước. Đoạn tiếp theo, bước tổng hợp và lần thử lại phải chờ duyệt mới.
- [ ] Xác nhận không gửi audio, metadata riêng, nội dung chéo dự án hoặc lịch sử. Nhật ký không chứa prompt, khóa hay kết quả. Lỗi, redirect, thiếu model và tác vụ nền không gây gửi thêm. Kiểm tra trở về OFFLINE và giữ nguyên phân loại riêng tư.
- [ ] LA-03/05. Kiểm số lần mở tệp thesis, retrieval, cache, media, glossary, lịch sử, eval và báo cáo trước và sau phiên kết hợp. Không còn dấu nhận biết chéo.
- [ ] LA-04/06. Kiểm quyền hiệu lực của tài khoản chuẩn trên bản thử, loopback, Host, Origin, loại nội dung, kích thước POST, phiên và quyền từng route. Từ chối khi thiếu quyền.
- [ ] LA-08/11. Kiểm định dạng, đường dẫn, hạn mức, timeout, dọn tạm và commit bị gián đoạn. Không chạy macro, không mở URL, không tin chỉ dẫn trong dữ liệu hoặc đầu ra.
- [ ] LA-09/13. Kiểm nguồn, revision, hash, chữ ký, quyền CI, CodeQL nếu có, lock, staged files và bí mật. Không chạy trình cài chưa xác minh.
- [ ] Quyền riêng tư. Kiểm log lỗi, metadata xuất, hạn lưu, thu hồi, mã hóa và quyền truy cập backup. Không có nội dung hoặc khóa trong biên bản.
- [ ] LA-12. Restore cách ly, so hash, đo RPO/RTO, thử rollback và kiểm tra cả hai dự án nếu dùng chung runtime.
- [ ] Hiệu năng. So thời gian, RAM/VRAM và dung lượng với mốc đã duyệt trên cùng fixture. Ghi sai lệch và quyết định.
- [ ] Cập nhật README, chính sách, mô hình đe dọa, phát hiện, giới hạn chưa thử và kế hoạch quay lui. Chưa đóng mục thiếu bằng chứng.

Rà lại hằng tháng và sau thay đổi gói, model hoặc quyền. Bản v2.12.1 của security_check.py có gọi mạng và ghi tệp. Bản thử v2.12.2 chỉ kiểm tra cục bộ. Xem HARDENING_2_12_2.md. Đợt v2.12.1 chỉ rà tĩnh, không có mục kiểm thử động nào được đánh dấu đạt.

## Duyệt Claude trên web · v2.12.2

- [ ] Dùng API giả kiểm tra web từ chọn bài tới kết quả, phiên và Origin, hết hạn khi xử lý, thiếu khóa, thay khóa, dữ liệu ngoài phạm vi, duyệt lại sau che, hai lần bấm đồng thời và không thực thi HTML trong kết quả.

Xem [biên bản web](CLAUDE_WEB_REPORT.md).
