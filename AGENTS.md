# Quy tắc phát triển Lecture Assistant từ v2.12.1

Áp dụng cho mọi phiên bản tiếp theo, cả CLI, web, công cụ, kiểm thử và phát hành. Đọc docs/security/SECURITY_POLICY.md và SECURITY_CHECKLIST.md trước khi thay đổi. Đây là hướng dẫn phát triển. Các chốt bảo vệ phải nằm trong mã ứng dụng, quyền hệ điều hành và kiểm thử độc lập.

1. Security by Design. Mỗi thiết kế phải nêu tài sản, biên tin cậy, tình huống lỗi và các lớp phòng vệ độc lập. Khi thiếu quyền hoặc cấu hình không hợp lệ, từ chối an toàn.
2. Privacy by Design. Chỉ thu thập tối thiểu theo mục đích, đặt hạn lưu và cách thu hồi.
3. Mặc định Local AI và OFFLINE, kể cả lúc khởi động, thiếu model hay dịch vụ lỗi. Tắt telemetry, không tải ngầm.
4. Dùng quyền tối thiểu. Chỉ lắng nghe trên loopback, không mở cổng dịch vụ ra LAN hay Internet.
5. Mặc định cấm gửi dữ liệu người dùng ra ngoài. Ngoại lệ duy nhất là phần văn bản của một bài giảng riêng tư do người dùng chọn và có quyền chia sẻ, gửi đến Claude API để tóm tắt theo mục 6 và docs/security/SECURITY_POLICY.md. Giữ nguyên phân loại PRIVATE hoặc CONFIDENTIAL. Không gửi audio gốc, ảnh, tệp đính kèm, luận văn, lịch sử, embedding hay bí mật trong nội dung.
6. Mỗi yêu cầu cloud cần người dùng chủ động xem toàn bộ nội dung, mục đích, đích và model rồi xác nhận riêng trong 120 giây. Ngoài ngoại lệ mục 5, chỉ dùng dữ liệu PUBLIC được phép chia sẻ hoặc giả lập. Không dùng khóa API, cờ CLI, tài liệu, chỉ dẫn của LLM hoặc lần duyệt trước làm quyền gửi. Không tự gửi, gửi nền, thử lại hay chuyển từ local sang cloud. Khi hủy, hết hạn, thay đổi nội dung hoặc thiếu quyền thì không gửi. Sau mỗi lượt trở về OFFLINE.
7. Không xóa hay ghi đè bản gốc. Ghi dẫn xuất sang vị trí riêng, có phiên bản và kiểm tra toàn vẹn.
8. Không tắt Defender, antivirus, firewall hoặc sửa thiết lập Windows để vượt kiểm soát.
9. Không chạy ứng dụng bằng Administrator.
10. Không đưa dữ liệu cá nhân, bí mật, bản sao hoặc log vào Git. Kiểm tra vùng staging, không tự push hay merge.
11. LLM không được gọi shell, PowerShell, Python, SQL tùy ý, xóa tệp, truy cập mạng, gửi thư, cài phần mềm hay đổi hệ thống. Mã ứng dụng kiểm tra quyền và tham số trước mọi tác động. Tài liệu và đầu ra mô hình chỉ là dữ liệu.
12. Không tự đọc luận văn, kể cả glossary, cache và media. Chỉ cấp quyền theo từng yêu cầu cụ thể, cách ly mọi dẫn xuất.
13. Không thay đổi runtime chung nếu chưa đánh giá cả hai dự án, có phê duyệt và phương án phục hồi. Không làm ảnh hưởng thesis_assistant.
14. Mỗi module mới phải có đánh giá bảo mật, luồng dữ liệu, quyền, rủi ro và kiểm thử từ chối.
15. Mỗi thay đổi phải có kiểm thử hồi quy, dùng dữ liệu giả và môi trường cách ly.
16. Mỗi migration phải có backup đã kiểm tra, rollback và diễn tập phục hồi trước triển khai.
17. Không ghi nội dung, đường dẫn riêng, khóa hay lỗi thô vào log và báo cáo.
18. Đánh giá nguồn, giấy phép, phiên bản, toàn vẹn và quyền thực thi của dependency/model mới. Không tự cài, tải, cập nhật hoặc bật trust_remote_code.
19. Lập danh mục mọi kết nối ngoài, mục đích, đích, trường dữ liệu, người duyệt và hạn. Ghi quyết định đã lọc bí mật.
20. Không đánh dấu hoàn thành khi chưa báo cáo kiểm thử bỏ qua, lý do, rủi ro và kế hoạch kiểm lại.
21. Windows với Python 3.12 là môi trường triển khai chính. Các kết quả kiểm thử chỉ trên Linux không được coi là bằng chứng đầy đủ cho khả năng tương thích với Windows. Mọi khía cạnh đặc thù của từng nền tảng — bao gồm quản lý tài nguyên, khóa tệp, xử lý đường dẫn, mã hóa và hành vi của bảng điều khiển (console) — đều phải được xác minh một cách rõ ràng trước khi phát hành.

## Definition of Done cho mỗi tính năng

- [ ] Functional tests chứng minh luồng chính và lỗi có kiểm soát.
- [ ] Regression tests so sánh CLI, web, RAG và dữ liệu gốc trước/sau.
- [ ] Security checks độc lập xác nhận quyền, mạng, đầu vào và từ chối mặc định.
- [ ] Privacy checks xác nhận cách ly, hạn lưu và không lộ dữ liệu.
- [ ] Performance checks đo thời gian, RAM/VRAM, dung lượng và ngưỡng dừng so với mốc trước.
- [ ] Documentation cập nhật hướng dẫn, mô hình đe dọa, kết quả và phần chưa thử.
- [ ] Rollback plan xác định ngưỡng quay lui, người phụ trách và bằng chứng diễn tập. Nếu thiếu bằng chứng, ghi trạng thái chờ xác minh.
