# P0.3 · Kiểm tra NTFS và diễn tập phục hồi

21/12/2026 · Lecture Assistant v2.12.2 · Trạng thái chờ xác minh quyền và kho đích thật

**Kết luận** — Phục hồi và quay lui trên dữ liệu giả đạt. Chưa thể xác nhận máy đủ điều kiện bảo vệ dữ liệu thật. Theo lựa chọn của chủ máy, không sao lưu, đọc nội dung hoặc khôi phục dữ liệu cá nhân. Không đổi ACL, không đổi shared runtime, không kết nối Internet, không cài gói, không stage hoặc commit.

## LA-04 · High · NTFS

Ổ D sử dụng NTFS. app/ntfs_audit.ps1 đọc DACL theo SID, không in tên tài khoản. Công cụ mở từng handle thư mục hiện có bằng OPEN_EXISTING với từng quyền riêng biệt rồi đóng ngay. Không tạo tệp thử, không thay đổi thư mục và không đọc nội dung luận văn. Chỉ kiểm tra các vị trí cố định, bỏ qua đường dẫn có reparse point.

| Phạm vi | ACE Allow của BUILTIN Users | Token tiến trình hiện tại |
|---|---|---|
| Gốc dự án và app | Trực tiếp, đọc, thực thi, ghi | Liệt kê được, bốn quyền thay đổi bị từ chối |
| data, data/lectures, data/lecture_out | Trực tiếp, đọc, thực thi, ghi | Như trên |
| index | Trực tiếp, đọc, thực thi, ghi | Như trên |
| index/lecture-v2 | Chưa có thư mục | Chưa kiểm tra |
| runtime | Trực tiếp, đọc, thực thi, ghi | Như trên |
| runtime/python_env | Kế thừa, đọc, thực thi, ghi | Như trên |

Bốn quyền được thử là thêm tệp, thêm thư mục, xóa đối tượng con và thay DACL. Mặt nạ ACE quan sát được là 1180095. Token trong môi trường kiểm tra bị hạn chế. Việc bị từ chối không chứng minh người dùng Windows khác cũng bị từ chối. Quyền ở thư mục không kết luận được quyền trên mọi tệp con. Chưa có bằng chứng truy cập trái phép.

**Điều kiện đóng LA-04** — Chủ máy và người quản lý runtime cần xác minh bằng hai tài khoản chuẩn trên bản sao cách ly của cả hai dự án, lưu DACL ban đầu trong kho bảo vệ, thử phục hồi DACL, kiểm tra người dùng khác không ghi vào mã, học liệu hoặc runtime. Chủ dữ liệu cần đọc được nguồn và ghi được vùng dẫn xuất. Không cắt kế thừa hoặc đổi ACL trên máy đang dùng trong giai đoạn này.

## LA-12 · Diễn tập đầy đủ và gia tăng

app/recovery.py chỉ tạo fixture tổng hợp trong vùng tạm duy nhất. Không có tham số nhận thư mục nguồn thật. Tệp WAV là mẫu byte để kiểm tra toàn vẹn, không phải ghi âm có thể nghe. Nguồn, kho và thư mục phục hồi được tách riêng trong cùng vùng tạm. Không nhân bản lịch sử hoặc thư mục luận văn giả.

| Bước | Kết quả |
|---|---|
| Bản đầy đủ | 3 tệp |
| Bản gia tăng | 1 tệp thay đổi, 1 tệp thêm mới |
| Phục hồi mới nhất | 4/4 tệp khớp SHA-256, 11,04 ms trong lần đo |
| Quay lui về bản đầu | 3/3 tệp khớp, không ghi đè nguồn |
| Thử lỗi | Từ chối bản nền hỏng, gia tăng hỏng, thiếu bản nền, thiếu mắt xích, manifest bị thay và tệp thừa |

Manifest chứa mã dự án, schema, mã bản trước và hash. Biên nhận độc lập nằm trong bộ nhớ của phiên diễn tập. Mỗi lần phục hồi tạo thư mục mới, kiểm tra trước khi công bố. Vùng tạm tự dọn sau khi kết thúc. Không có bản sao lưu thật hoặc kho lâu dài. SHA-256 kiểm tra toàn vẹn, không thay thế xác thực nguồn hay mã hóa. Phép đo không chứng minh RTO 4 giờ hoặc RPO 24 giờ trên máy thật.

**Điều kiện đóng LA-12** — Cần kho riêng được duyệt, mã hóa và cách ly vật lý, biên nhận bền vững được bảo vệ, xác minh quyền sau restore, diễn tập trên quy mô đại diện và đo RPO/RTO. Bước sử dụng dữ liệu thật nằm ngoài phạm vi đã chọn.

## Claude API · Tương thích với OFFLINE

Khôi phục lựa chọn CLI --llm claude, không khôi phục tự động gửi khi có khóa. Chỉ dành cho dữ liệu công khai được phép chia sẻ hoặc giả lập, xác nhận tương tác từng lần. Xem lệnh mẫu trong README. Không áp dụng cho học liệu cá nhân. Không có cơ chế tự phân loại chính xác nội dung, người vận hành phải kiểm tra toàn bộ bản xem trước.

app/claude_optin.py dùng HTTPS xác thực chứng chỉ tới api.anthropic.com/v1/messages. Gửi model, giới hạn token, prompt chứa đoạn transcript hoặc phần tổng hợp đã duyệt và khóa xác thực trong header. Không gửi tệp audio qua API này. Không proxy theo môi trường, chuyển hướng hoặc retry tự động. Hủy hoặc hết hạn thì không gửi. index/claude-decisions.jsonl lưu mã việc, thời gian, loại dữ liệu, mục đích, vai trò, đích và kết quả, không lưu khóa hoặc prompt. Kết quả CLI tách riêng. Đã đối chiếu đường dẫn và phiên bản API với mã client có sẵn, chưa xác minh dịch vụ thật, quyền tài khoản, tính khả dụng của model, chi phí hoặc phản hồi thực tế.

## Kiểm thử và quay lui

| Bộ kiểm thử | Kết quả |
|---|---|
| test_recovery.py | 7/7 đạt |
| test_claude_optin.py | 10/10 đạt, dùng khóa giả và vận chuyển mô phỏng |
| test_security.py | 25/25 đạt, gồm phục hồi chỉ mục giả và từ chối truy cập chéo |
| Tổng | 42/42 đạt. Git diff --check với cr-at-eol đạt, staging trống |

Một kiểm tra log từng khớp nhầm từ second trong tên trường validity_seconds. Đã đổi chuỗi mẫu thành dấu nhận biết riêng và chạy lại. Chưa chạy bộ v2.13 đang được phát triển riêng, giao diện thật, Claude thật, GPU, kiểm thử chéo hai dự án hoặc kiểm thử từ tài khoản Windows thứ hai. Chưa có người kiểm thử độc lập phê duyệt.

Tại thư mục gốc, chạy PowerShell không nâng quyền. Nếu chính sách máy chặn script, giữ nguyên chính sách.

~~~powershell
& .\app\ntfs_audit.ps1
$python = '..\runtime\python_env\Scripts\python.exe'
& $python -I -B -X utf8 app/recovery.py
& $python -I -B -X utf8 tests/test_recovery.py
& $python -I -B -X utf8 tests/test_claude_optin.py
& $python -I -B -X utf8 tests/test_security.py
~~~

Nếu nghi ngờ dữ liệu gửi sai, hủy ở màn hình duyệt, dừng tác vụ và giữ auto hoặc none. Nếu kiểm tra hash thất bại, không chuyển đường dẫn làm việc. Chỉ phục hồi chuỗi nguyên vẹn vào vị trí mới. Không có migration, thay đổi quyền hay runtime để đảo. Không reset toàn bộ cây đang có công việc v2.13.

## Claude riêng tư · Cập nhật v2.12.2

Ghi chú sau thời điểm lập biên bản. Giới hạn public và synthetic trong biên bản này mô tả bản cũ. CLI nay có thêm chế độ private. Xem [biên bản kiểm thử](CLAUDE_PRIVATE_REPORT.md).
