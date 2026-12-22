# Quy tắc phát triển Lecture Assistant

1. Security by Design. Mỗi thiết kế phải nêu tài sản, biên tin cậy, tình huống lỗi và các lớp phòng vệ độc lập. Khi thiếu quyền hoặc cấu hình không hợp lệ, từ chối an toàn.
2. Privacy by Design. Chỉ thu thập tối thiểu theo mục đích, đặt hạn lưu và cách thu hồi.
3. Mặc định Local AI và OFFLINE, kể cả lúc khởi động, thiếu model hay dịch vụ lỗi. Tắt telemetry, không tải ngầm.
4. Dùng quyền tối thiểu. Chỉ lắng nghe trên loopback, không mở cổng dịch vụ ra LAN hay Internet.
5. Phạm vi dữ liệu. Mặc định không gửi dữ liệu người dùng. Ngoại lệ duy nhất cho dữ liệu riêng là văn bản cần thiết của một bài giảng được chọn, có quyền chia sẻ, để Claude tóm tắt theo SECURITY_POLICY.md. Giữ nhãn PRIVATE hoặc CONFIDENTIAL. Ngoài ngoại lệ này, chỉ dùng PUBLIC được phép chia sẻ hoặc dữ liệu giả lập. Không gửi audio, ảnh, tệp đính kèm, luận văn, lịch sử, embedding hoặc bí mật trong nội dung.
6. Cơ chế duyệt áp dụng cho mọi trường hợp ở mục 5. Hiển thị toàn bộ nội dung, mục đích, đích, model và chi phí có thể phát sinh. Mặc định hủy. Mỗi lần duyệt trong 120 giây chỉ cho một POST. Đổi nội dung, đổi khóa, hủy, hết hạn hoặc thiếu quyền thì không gửi. API key, CLI, tài liệu, LLM và lần duyệt trước không cấp quyền. Không gửi nền, retry, redirect hay tự chuyển cloud. Kết thúc luôn về OFFLINE.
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

## Điều kiện nghiệm thu

Kiểm tra luồng chính, lỗi, quyền, riêng tư và hồi quy trên fixture cách ly. Giữ nguồn nguyên vẹn. Báo số đo, giới hạn, người phụ trách và cách quay lui trong PR. Khi không áp dụng, nêu lý do. Không tạo thêm báo cáo trùng lặp.

Với thay đổi ảnh hưởng hiệu năng, so năm lượt sau một lần làm nóng trên cùng máy và fixture. Ngưỡng đề xuất để dừng và rà lại là trung vị thời gian tăng trên 15%, đỉnh RAM hoặc VRAM tăng trên 10%, dung lượng tăng trên 20%. Nếu mốc bằng 0, giải trình mức dùng mới.

Với migration, diễn tập khôi phục trước triển khai. Mục tiêu là không mất giao dịch đã commit khi dừng ghi, đọc lại trong 15 phút và đối chiếu toàn vẹn 100%. Dừng nếu sai dữ liệu, vượt thời gian hoặc còn khóa tệp. Giữ nguyên bản gốc và phục hồi trên bản sao.
