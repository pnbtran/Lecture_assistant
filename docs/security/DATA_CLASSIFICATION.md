# Kiểm kê và phân loại dữ liệu

Kiểm kê logic theo mã, không xác nhận sự tồn tại hoặc nội dung từng tệp. Chủ máy quản lý quyền và duyệt thời hạn. Dẫn xuất, bản tạm và bản sao kế thừa mức cao nhất của nguồn. Chưa rõ nguồn thì cách ly ở CONFIDENTIAL, nghi chứa khóa thì xử lý như SECRET.

| Mức | Phạm vi | Quyền tối đa |
|---|---|---|
| PUBLIC | Đã kiểm tra quyền công bố, không chứa dữ liệu người dùng | Có thể chia sẻ sau duyệt |
| INTERNAL | Cấu hình không có bí mật, thông tin vận hành | Nội bộ máy, hạn chế xuất |
| PRIVATE | Dữ liệu cá nhân và hoạt động học tập | Chủ dữ liệu, tác vụ được cấp quyền |
| CONFIDENTIAL | Ghi âm nhiều người, học liệu hạn chế, nghiên cứu chưa công bố | Theo dự án, mục đích và từng lượt |
| SECRET | Khóa, token, thông tin phục hồi | Chỉ chủ thể xác thực và tiến trình cần dùng |

## Ngoại lệ chuyển dữ liệu có xác nhận

Văn bản bài giảng PRIVATE hoặc CONFIDENTIAL có thể được gửi tới Claude API chỉ để tóm tắt theo [chính sách bảo mật](SECURITY_POLICY.md). Phê duyệt không hạ mức bảo mật và không mở rộng sang âm thanh gốc, dữ liệu SECRET hoặc các tài liệu CONFIDENTIAL khác.

## Danh mục và hạn lưu đề xuất

| Tài sản | Vị trí hoặc dấu vết | Mức tối thiểu | Vòng đời |
|---|---|---|---|
| Mã ví dụ tổng hợp đã duyệt | Fixture tách riêng | PUBLIC | Theo phiên bản |
| Cấu hình, manifest gói | setup, requirements, cấu hình không chứa khóa | INTERNAL | Theo phiên bản, rà mỗi lần phát hành |
| Audio, ảnh bảng và EXIF | data/lectures, boards.py:62–66 | CONFIDENTIAL | Giữ gốc, rà cuối học kỳ |
| PDF, Word, Excel, ghi chú | Vùng học liệu, rag.py:384–395 không liệt kê Word | CONFIDENTIAL | Rà cuối học kỳ, Word chưa duyệt thì cách ly |
| Transcript, SRT, OCR, tóm tắt | lecture_tool.py:351–356, boards.py:208 | CONFIDENTIAL | Rà cùng nguồn, tách phiên bản |
| Embedding, vector database dạng tệp, chunk, BM25 | index/, rag.py:527–530,659 | CONFIDENTIAL | Tạo lại khi nguồn hoặc quyền đổi |
| SQLite nếu bổ sung | Chưa xác nhận sử dụng | CONFIDENTIAL | Kèm journal/WAL, theo nguồn và migration |
| Hội thoại, câu hỏi, trích dẫn | index/history.jsonl | PRIVATE | Mặc định không lưu, nếu duyệt tối đa 30 ngày |
| Bộ đánh giá, kết quả benchmark | eval.py:118–132,284, bench.py:178–181 | PRIVATE | Ưu tiên tổng hợp, rà sau 30 ngày |
| Đề ôn, HTML, TSV, báo cáo | exam.py:189–225 | CONFIDENTIAL | Rà cuối học kỳ, không công bố tự động |
| Tệp tạm, cache nội dung | app.py:286, rag.py:435–439 | CONFIDENTIAL | Tạm đến hết việc, rà phần sót trong 24 giờ |
| Log kỹ thuật đã lọc | Vùng riêng theo dự án | INTERNAL | 14 ngày, không lưu nội dung |
| Backup | Kho độc lập ngoài Git | CONFIDENTIAL | Theo BACKUP_RECOVERY.md |
| Credentials, khóa phục hồi | Kho bí mật hệ điều hành đề xuất | SECRET | Thu hồi khi đổi quyền hoặc nghi lộ |

Các thời hạn là mốc đề xuất để duyệt, không phải lệnh xóa. Không hạ mức chỉ vì đã đổi tên, tách đoạn hoặc vector hóa.
