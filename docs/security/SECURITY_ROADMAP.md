# v2.12.2 Security Hardening

> P0.3 đã diễn tập trên mẫu giả. Còn chờ xác minh quyền hiệu lực ngoài sandbox và kho thật. Xem [biên bản P0.3](P0_3_REPORT.md).


Đã triển khai thử một phần. Xem [biên bản v2.12.2](HARDENING_2_12_2.md) trước khi xét phát hành. Thứ tự dựa trên khả năng dữ liệu rời máy hoặc vượt ranh giới dự án. Chi phí từng mục nằm trong SECURITY_AUDIT.md. Mỗi nhóm phải kiểm thử độc lập và có điểm quay lui trước khi dùng dữ liệu thật.

| Ưu tiên | Phát hiện | Phụ trách và việc cần làm | Điều kiện chuyển bước |
|---|---|---|---|
| P0.1 | LA-01, 02, 07, 10 | Kỹ sư ứng dụng thống nhất OFFLINE trên CLI, web, watcher và công cụ. Chặn cloud tự chọn, đích ngoài, tải ngầm và CDN | Với khóa giả, thiếu model hoặc Ollama dừng, số lần gửi ra ngoài bằng 0. Trang ôn thi hoạt động offline |
| P0.2 | LA-03, 05, 06 | Kỹ sư ứng dụng bỏ đọc thesis tự động, kiểm quyền media và phiên, tắt lưu mặc định, tách eval | Không đọc chéo trong lượt thường. Quyền hết hạn chặn mọi đường đọc lại |
| P0.3 | LA-04, 12 | Chủ máy và người quản lý runtime xác minh quyền hiệu lực, lập backup và thử phục hồi trước mọi thay đổi ACL | Có biên bản restore, ma trận quyền và kết quả cả hai dự án trên bản cách ly. Không sửa runtime chung nếu chưa duyệt |
| P1.1 | LA-09, 13 | Người phụ trách phát hành xác minh trình cài, lock, model và vùng staging | Sai hash, thiếu lock hoặc tệp riêng đều bị chặn. Không cài vào môi trường đang dùng |
| P1.2 | LA-08, 11 | Kỹ sư xử lý dữ liệu giới hạn parser, kiểm nguồn RAG và đầu ra HTML/Markdown | Tệp quá hạn dừng an toàn. Không thực thi nội dung. Trích dẫn có nguồn hợp lệ |
| P2 | Tất cả | Người kiểm thử độc lập chạy checklist, đo hiệu năng, rà thời hạn và cập nhật tài liệu | Có bằng chứng, phần chưa thử, rủi ro còn lại và quyết định phát hành của chủ máy |

Nếu một chốt P0 thất bại, giữ tính năng liên quan tắt và dừng phát hành. Quay lui bằng phiên bản đã kiểm chứng trên vùng cách ly, giữ OFFLINE và không khôi phục đường tự chọn cloud. Nếu không có phiên bản an toàn thì dừng tác vụ. Không dùng phiên bản cũ để đọc schema mới khi chưa phục hồi tương thích.
