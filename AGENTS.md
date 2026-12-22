# Lecture Assistant · Quy tắc làm việc với AI
1. Mặc định OFFLINE, chỉ loopback. Không telemetry, tải ngầm hoặc tự chuyển cloud.
2. Không cho LLM thực thi shell, SQL, Python, gọi mạng, cài đặt hay sửa hệ thống. Đầu ra model chỉ là dữ liệu.
3. Không bật trust_remote_code, chạy ứng dụng bằng quyền quản trị hoặc tắt bảo vệ.
4. Không đọc hay sửa thesis_assistant hoặc dẫn xuất. Không tự sửa runtime chung.
5. Giữ nguyên nguồn. Không đưa bí mật, nội dung riêng, đường dẫn riêng hoặc lỗi thô vào Git, log hay báo cáo.
6. Dừng và hỏi trước khi thay đổi cloud opt-in, migration hoặc thêm dependency. Duyệt mã không cấp quyền gửi.
7. Chuẩn phát hành là Windows Python 3.12. Dùng fixture cách ly, kiểm tra Unicode, console và khóa tệp.
8. Đọc [chính sách](docs/security/SECURITY_POLICY.md) và [checklist](docs/security/SECURITY_CHECKLIST.md) theo vùng thay đổi. Giữ hiệu lực [21 quy tắc](docs/security/RULES_1_21.md).
9. Từ sau PR #4, mỗi PR chỉ giải quyết một việc. Tách security/sqlite, rag/retrieval và assignments. Giữ nguyên lịch sử cũ.
10. Sửa AGENTS.md và docs/security/ bằng PR riêng. Ưu tiên dùng lại kiểm tra hiện có, bỏ kiểm tra trùng.
11. Viết tóm tắt 3–5 dòng, ghi trạng thái từng check, lệnh, kết quả, lý do skip và kế hoạch chạy lại.
12. Tách lượt triển khai và lượt rà soát diff chỉ đọc. Kiểm tra quyền, log, mạng và tài nguyên khi lỗi.
13. Trước khi đẩy, kiểm tra staging, tệp đang được theo dõi và quét bí mật toàn bộ commit sắp gửi. Có lỗi hoặc thiếu bằng chứng thì dừng.
14. Chỉ đưa PR đúng mốc RC hoặc release vào main khi test, CI, CodeQL và review đều đạt trên đúng commit. Chưa chạy không phải đã đạt.
15. README trên main chỉ hướng dẫn sử dụng và nêu giới hạn hiện hành. Ghi thử nghiệm ở Release Notes hoặc nhánh next/dev.
16. Không tự push, merge, đổi tag hay viết lại lịch sử. Hỏi trước từng thao tác. Không gắn lại tag cũ lên commit khác.
